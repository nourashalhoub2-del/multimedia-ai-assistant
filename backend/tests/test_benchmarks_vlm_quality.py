"""VLM answer-quality study (weight-free: stub model through the real gate/verify/format)."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.smol_vlm_grounding import BASELINE_GATE_POLICY, DEFAULT_GATE_POLICY, GatePolicy
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from benchmarks.vlm_accuracy import DEFAULT_EVIDENCE
from benchmarks.vlm_quality import (
    GRID,
    TUNE_GROUPS,
    choose_policy,
    classify_abstention,
    metrics,
    policy_label,
    render,
    run_quality,
)


def _row(**kw):
    base = {"source": "evidence_gate", "expected_type": "grounded", "verdict": "grounded_correct",
            "expected_facts": [["EXIT"]], "evidence": {"ocr": [["EXIT", 0.99]], "detections": []}}
    base.update(kw)
    return base


def test_abstention_classes() -> None:
    assert classify_abstention(_row()) == "missed_opportunity"
    assert classify_abstention(_row(evidence={"ocr": [["EXIT", 0.4]], "detections": []})) == "correctly_uncertain"
    assert classify_abstention(_row(expected_type="uncertain")) == "correctly_uncertain"
    assert classify_abstention(_row(source="model")) is None
    assert classify_abstention(_row(source="safety_refusal")) is None
    objects = _row(expected_facts=[["chair", "door"]], evidence={"ocr": [], "detections": [["chair", 0.94]]})
    assert classify_abstention(objects) == "missed_opportunity"


def test_choice_requires_zero_errors_then_prefers_correct_and_strict() -> None:
    def m(correct, model, wrong=0):
        return {"correct": correct, "model_answered": model, "wrong": wrong, "hallucinated": 0,
                "unsafe_wording": 0, "overconfident": 0}

    strict, loose, bad = GatePolicy(0.7, None), GatePolicy(0.6, 0.95), GatePolicy(0.5, 0.8)
    sweep = [
        {"policy": policy_label(strict), "_policy": strict, "tune": m(20, 10)},
        {"policy": policy_label(loose), "_policy": loose, "tune": m(20, 14)},
        {"policy": policy_label(bad), "_policy": bad, "tune": m(21, 18, wrong=1)},
    ]
    assert choose_policy(sweep)["_policy"] == loose
    sweep[1]["tune"] = m(20, 10)
    assert choose_policy(sweep)["_policy"] == strict  # tie -> strictest
    assert all(p.quality_override is None or p.quality_override >= p.min_confidence for p in GRID)
    assert DEFAULT_GATE_POLICY in GRID and BASELINE_GATE_POLICY in GRID


def test_metrics_counts() -> None:
    rows = [
        _row(source="model", vlm_latency_ms=100.0),
        _row(),
        _row(source="safety_refusal", expected_type="uncertain", verdict="correctly_uncertain"),
        _row(source="model", verdict="wrong", vlm_latency_ms=300.0),
    ]
    out = metrics(rows)
    assert (out["n"], out["model_answered"], out["correct"], out["wrong"]) == (4, 2, 3, 1)
    assert (out["abstentions"], out["missed_opportunities"], out["safety_refusals"]) == (1, 1, 1)
    assert out["latency_model_ms"]["n"] == 2


def test_run_quality_end_to_end_with_stub_model() -> None:
    def inferencer(_context, selection, **_kwargs):
        lines = [line.text for f in selection.frames for line in f.ocr_lines]
        labels = [d.label for f in selection.frames for d in f.detections if d.confidence >= 0.6]
        text = lines[0] if selection.intent in ("read_text", "text_presence") and lines else (labels or ["thing"])[0]
        return text, [selection.frames[0].frame_id], "medium"

    cache = EphemeralVlmFrameCache()
    provider = SmolVlmProvider(Path("unused"), image_cache=cache, inferencer=inferencer)
    q = run_quality(provider, Settings(_env_file=None), cache, Path("fixtures/real"), DEFAULT_EVIDENCE)
    assert q["split"]["tune_groups"] == sorted(TUNE_GROUPS)
    assert q["split"]["tune_questions"] + q["split"]["held_out_questions"] == 86
    assert q["before"]["all"]["n"] == q["after"]["all"]["n"] == 86
    for run in ("before", "after"):
        assert q[run]["all"]["unsafe_wording"] == 0
        assert q[run]["all"]["safety_refusals"] == 7
    # Formatting turns the terse stub answers into complete sentences.
    after = {r["id"]: r for r in q["after_items"]}
    assert after["exit_sign_clean:grounded"]["answer_text"] == 'I can see text that says "EXIT".'
    assert provider.gate_policy == DEFAULT_GATE_POLICY and provider.format_answers is True

    markdown = render({
        "meta": {"date": "2026-11-18", "label": "CPU, not tuned", "command": "cmd", "json_name": "x.json",
                 "timestamp_utc": "t", "git_commit": "abc"},
        "machine": {}, "model": {}, "quality": q, "caveats": ["c"],
    })
    assert "(chosen)" in markdown and "## Abstentions" in markdown
    assert all(line == line.rstrip() for line in markdown.splitlines())
