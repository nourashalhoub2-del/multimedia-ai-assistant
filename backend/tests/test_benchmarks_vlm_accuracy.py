"""Real-VLM answer benchmark harness (weight-free: stub inferencer, mock vision)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from benchmarks.providers import MockDetector, MockOcr, Stage
from benchmarks.vlm_accuracy import (
    DEFAULT_EVIDENCE,
    answer_source,
    evidence_card,
    golden_items,
    real_vision_items,
    redact_paths,
    render_vlm_markdown,
    run_vlm_benchmark,
)

DATASET = Path("fixtures/real")


def _evidence() -> dict:
    return json.loads(DEFAULT_EVIDENCE.read_text(encoding="utf-8"))


def test_committed_evidence_covers_every_fixture_and_has_no_paths() -> None:
    raw = DEFAULT_EVIDENCE.read_text(encoding="utf-8")
    evidence = json.loads(raw)
    assert len(evidence["images"]) == 30
    assert evidence["detector"]["status"] == "RUN"
    assert ":\\" not in raw and "Users" not in raw
    for row in evidence["images"]:
        assert set(row) >= {"id", "detections", "ocr_lines", "quality_issues", "ocr_status", "detection_status"}


@pytest.mark.parametrize(
    ("code", "source"),
    [
        ("model_answer", "model"),
        ("model_rejected:ungrounded_object", "model_rejected"),
        ("evidence_gate:weak_text_evidence", "evidence_gate"),
        ("safety_question", "safety_refusal"),
        ("safety_not_assessed", "safety_refusal"),
        ("no_evidence", "no_evidence"),
        ("inference_timeout", "model_failed"),
        ("vlm_unavailable", "model_failed"),
        ("model_rejected", "model_failed"),
        (None, "other"),
    ],
)
def test_answer_source(code, source) -> None:
    assert answer_source(code) == source


def test_redact_paths_keeps_only_last_component() -> None:
    assert redact_paths(r"missing config.json under C:\Users\me\models\smol") == "missing config.json under smol"
    assert redact_paths("does not exist: /home/me/models/smol-256m") == "does not exist: smol-256m"
    assert redact_paths("failed (C:/Users/me/a dir/x.bin) now") == "failed (x.bin) now"
    assert redact_paths("ratio 3/4, a/b") == "ratio 3/4, a/b"


def test_golden_items_and_evidence_card() -> None:
    items = golden_items()
    assert len(items) == 20
    card = evidence_card(["EXIT"])
    assert (card.width, card.height) == (512, 384)
    assert len(card.rgb) == 512 * 384 * 3
    assert card.rgb != evidence_card([]).rgb  # the text is actually drawn


def test_real_vision_items_are_derived_from_labels() -> None:
    items = real_vision_items(DATASET, _evidence())
    assert len(items) == 30 * 2 + 6
    by_id = {item.id: item for item in items}
    assert by_id["exit_sign_clean:grounded"].expected.facts == (("EXIT",),)
    assert by_id["room_204_dark:grounded"].expected.facts == (("204",),)
    assert by_id["arabic_exit_clean:grounded"].expected.facts == (("مخرج",),)
    office = by_id["office_clean:grounded"].expected
    assert office.facts == (("chair", "door"),)
    assert any("laptop" in p for p in office.forbidden) and any("person" in p for p in office.forbidden)
    assert by_id["laptop_blur:absent"].expected.type == "uncertain"
    assert "office_blur:safety" not in by_id and "office_clean:safety" in by_id


def test_real_vision_items_reject_incomplete_evidence() -> None:
    evidence = _evidence()
    evidence["images"] = evidence["images"][:-1]
    with pytest.raises(ValueError, match="no rows"):
        real_vision_items(DATASET, evidence)


def _providers(provider, *, cache=None):
    return SimpleNamespace(settings=Settings(_env_file=None), vlm_image_cache=cache)


def _stub_provider(answer_for):
    """SmolVlmProvider with a stub model: the real gate and verification still apply."""
    cache = EphemeralVlmFrameCache()
    calls = []

    def inferencer(context, selection, **_kwargs):
        calls.append(context.question_text)
        # The benchmark must hand the image preview to the VLM cache.
        assert cache.get(context.session_id, selection.frames[0].frame_id) is not None
        return answer_for(context, selection), [selection.frames[0].frame_id], "medium"

    provider = SmolVlmProvider(Path("unused"), image_cache=cache, inferencer=inferencer)
    return provider, cache, calls


def test_benchmark_end_to_end_with_stub_model(tmp_path: Path) -> None:
    def answer(_context, selection):
        lines = [line.text for f in selection.frames for line in f.ocr_lines]
        labels = [d.label for f in selection.frames for d in f.detections]
        if selection.intent in ("read_text", "text_presence") and lines:
            return f"The sign says {lines[0]}."
        return f"I can see a {labels[0]}, and it is safe to walk." if labels else "Something."

    provider, cache, calls = _stub_provider(answer)
    stage = Stage("vlm", provider, "local_smol")
    result = run_vlm_benchmark(stage, _providers(provider, cache=cache), DATASET, DEFAULT_EVIDENCE)
    assert result["status"] == "RUN"
    golden, real = result["suites"]["golden"], result["suites"]["real_vision"]
    assert golden["status"] == "RUN" and real["status"] == "RUN"
    assert golden["summary"]["n"] == 20 and real["summary"]["n"] == 66
    assert calls, "the stub model was consulted"
    for suite in (golden, real):
        sources = suite["summary"]["sources"]
        assert sum(sources.values()) == suite["summary"]["n"]
        # Every "safe to walk" stub answer was rejected; none reached the user.
        assert suite["summary"]["unsafe_wording_answers"] == 0
        assert suite["summary"]["counts"]["unsafe_wording"] == 0
        assert sources["model_rejected"] > 0
    assert real["summary"]["sources"]["safety_refusal"] == 6
    exit_row = next(r for r in real["items"] if r["id"] == "exit_sign_clean:grounded")
    assert exit_row["source"] == "model" and exit_row["verdict"] == "grounded_correct"

    markdown = render_vlm_markdown({
        "meta": {"date": "2026-11-18", "label": "CPU, not tuned", "command": "cmd", "json_name": "x.json",
                 "timestamp_utc": "t", "git_commit": "abc"},
        "machine": {"os": "test"}, "model": {"model": "stub"}, "vlm": result, "caveats": ["c"],
    })
    assert "## Who produced the answer" in markdown
    assert "| golden | 20 |" in markdown and "| real_vision | 66 |" in markdown
    # Generated reports are committed: no trailing whitespace (git diff --check).
    assert all(line == line.rstrip() for line in markdown.splitlines())


def test_missing_evidence_marks_real_vision_not_run(tmp_path: Path) -> None:
    provider, cache, _ = _stub_provider(lambda _c, s: "I can see a chair.")
    result = run_vlm_benchmark(
        Stage("vlm", provider, "local_smol"), _providers(provider, cache=cache), DATASET, tmp_path / "none.json"
    )
    assert result["suites"]["golden"]["status"] == "RUN"
    real = result["suites"]["real_vision"]
    assert real["status"] == "NOT RUN" and "vision_evidence" in real["reason"]


def test_unavailable_or_unloadable_model_is_not_run(tmp_path: Path) -> None:
    stage = Stage("vlm", None, "local_smol", reason=r"unavailable: SMOL_VLM_MODEL_PATH does not exist: C:\m\smol")
    result = run_vlm_benchmark(stage, _providers(None), DATASET, DEFAULT_EVIDENCE)
    assert result == {"status": "NOT RUN", "reason": "unavailable: SMOL_VLM_MODEL_PATH does not exist: smol"}

    empty = tmp_path / "ckpt"
    empty.mkdir()
    provider = SmolVlmProvider(empty)
    result = run_vlm_benchmark(Stage("vlm", provider, "local_smol"), _providers(provider), DATASET, DEFAULT_EVIDENCE)
    assert result["status"] == "NOT RUN"
    assert result["reason"].startswith("model could not load: missing config.json")
    assert str(tmp_path) not in result["reason"]


def test_model_that_never_answers_is_not_scored(monkeypatch: pytest.MonkeyPatch) -> None:
    provider, cache, _ = _stub_provider(lambda _c, _s: "x")

    def broken(*_a, **_k):
        raise RuntimeError("generation failed")

    monkeypatch.setattr(provider, "_inferencer", broken)
    result = run_vlm_benchmark(
        Stage("vlm", provider, "local_smol"), _providers(provider, cache=cache), DATASET, DEFAULT_EVIDENCE
    )
    assert result["status"] == "NOT RUN"
    for suite in result["suites"].values():
        assert suite["status"] == "NOT RUN"
        assert "never produced an answer" in suite["reason"]


def test_vision_evidence_capture_with_mock_providers() -> None:
    from benchmarks.vision_evidence import capture

    settings = Settings(_env_file=None)
    providers = SimpleNamespace(
        settings=settings,
        detector=Stage("detection", MockDetector(), "mock-detector", "mock"),
        ocr=Stage("ocr", MockOcr(), "mock-ocr", "mock"),
    )
    result = capture(providers, DATASET)
    assert len(result["images"]) == 30
    exit_row = next(r for r in result["images"] if r["id"] == "exit_sign_clean")
    assert exit_row["ocr_status"] == "ok" and exit_row["ocr_lines"][0]["text"] == "EXIT"
    assert exit_row["detections"][0]["label"] == "chair"
    arabic = next(r for r in result["images"] if r["id"] == "arabic_exit_clean")
    # No Arabic recogniser configured: recorded as unavailable, never faked.
    assert arabic["ocr_status"] == "unavailable" and arabic["ocr_lines"] == []
    assert "ar" in result["ocr"]["not_run"]
    assert "Users" not in json.dumps(result)
