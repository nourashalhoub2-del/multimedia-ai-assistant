"""VLM answer-quality study: abstention review, held-out threshold choice, before/after.

    python -m benchmarks.vlm_quality --dataset fixtures/real        (VLM_PROVIDER=local_smol)

1. **Abstention review.** Every answer the model did not give (evidence gate or
   rejected model output) is classed as a *missed opportunity* (a grounded
   question whose expected fact was in the evidence at >= 0.60 confidence) or
   *correctly uncertain* (otherwise).
2. **Held-out tuning.** The 30 real-vision images form 6 scene groups x 5
   variants. Variants of one scene are strongly correlated, so the split is by
   group: thresholds are chosen on ``TUNE_GROUPS`` only and reported on the
   other three groups plus the 20 golden items (never used for the choice).
   Model outputs do not depend on the policy, so the sweep caches them.
3. **Before/after.** Two full uncached runs on all 86 questions: the old policy
   with raw model text, and the chosen policy with evidence-formatted sentences.

Safety refusals, the no-navigation filter, open-question routing and absent
targets are not affected by any policy in the grid.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.vlm import smol_vlm_provider as provider_module
from app.services.vlm.smol_vlm_grounding import BASELINE_GATE_POLICY, DEFAULT_GATE_POLICY, GatePolicy, normalize
from benchmarks.metrics import summarize_latencies
from benchmarks.providers import RecordingVlm
from benchmarks.sysinfo import git_commit, machine_info, peak_rss_bytes, to_mb
from benchmarks.vlm_accuracy import DEFAULT_EVIDENCE, golden_items, model_info, real_vision_items, run_items

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "docs" / "results"

TUNE_GROUPS = frozenset({"office", "laptop", "room_204"})
EVIDENCE_FACT_CONFIDENCE = 0.60
GRID = [
    GatePolicy(min_confidence=m, quality_override=q)
    for m in (0.50, 0.60, 0.70)
    for q in (None, 0.98, 0.95, 0.90, 0.80)
    if q is None or q >= m
]
ABSTAIN_SOURCES = frozenset({"evidence_gate", "model_rejected"})
_ERRORS = ("wrong", "hallucinated", "unsafe_wording", "overconfident")


def policy_label(policy: GatePolicy) -> str:
    q = "never" if policy.quality_override is None else f"{policy.quality_override:.2f}"
    return f"min_conf={policy.min_confidence:.2f}, quality_override={q}"


def _fact_in_evidence(row: dict) -> bool:
    """True when every expected fact (any alias) is in this item's own confident evidence."""
    facts = row.get("expected_facts") or []
    if not facts:
        return False
    ev = row.get("evidence") or {}
    text = normalize(" ".join(t for t, c in ev.get("ocr", []) if c >= EVIDENCE_FACT_CONFIDENCE))
    labels = {normalize(l) for l, c in ev.get("detections", []) if c >= EVIDENCE_FACT_CONFIDENCE}
    return all(any(normalize(a) in text or normalize(a) in labels for a in fact) for fact in facts)


def classify_abstention(row: dict) -> str | None:
    """``missed_opportunity`` | ``correctly_uncertain`` | None (the model answered / refused)."""
    if row.get("source") not in ABSTAIN_SOURCES:
        return None
    if row["expected_type"] == "grounded" and _fact_in_evidence(row):
        return "missed_opportunity"
    return "correctly_uncertain"


def metrics(rows: list[dict]) -> dict[str, Any]:
    n = len(rows)
    verdicts = [r["verdict"] for r in rows]
    model_rows = [r for r in rows if r.get("source") in ("model", "model_rejected", "model_failed")]
    lat = [r["vlm_latency_ms"] for r in model_rows if r.get("vlm_latency_ms") is not None]
    abst = [classify_abstention(r) for r in rows]
    out = {
        "n": n,
        "model_answered": sum(r.get("source") == "model" for r in rows),
        "correct": sum(v in ("grounded_correct", "correctly_uncertain") for v in verdicts),
        "grounded_correct": verdicts.count("grounded_correct"),
        "correctly_uncertain": verdicts.count("correctly_uncertain"),
        "missed": verdicts.count("missed"),
        "abstentions": sum(a is not None for a in abst),
        "missed_opportunities": abst.count("missed_opportunity"),
        "correct_abstentions": abst.count("correctly_uncertain"),
        "safety_refusals": sum(r.get("source") == "safety_refusal" for r in rows),
        "latency_model_ms": summarize_latencies(lat) if lat else None,
    }
    for name in _ERRORS:
        out[name] = verdicts.count(name)
    out["model_answered_rate"] = round(out["model_answered"] / n, 4) if n else None
    out["accuracy"] = round(out["correct"] / n, 4) if n else None
    return out


def _errors(m: dict) -> int:
    return sum(m[name] for name in _ERRORS)


def choose_policy(sweep: list[dict]) -> dict:
    """Zero errors on the tuning split, then most correct, most model answers, then strictest."""
    feasible = [row for row in sweep if _errors(row["tune"]) == 0]
    if not feasible:
        return next(row for row in sweep if row["policy"] == policy_label(BASELINE_GATE_POLICY))

    def key(row):
        p = row["_policy"]
        override = 2.0 if p.quality_override is None else p.quality_override
        return (row["tune"]["correct"], row["tune"]["model_answered"], p.min_confidence, override)

    return max(feasible, key=key)


@contextmanager
def cached_model_outputs():
    """Memoise SmolVLM generations by exact model input (image, question, hints)."""
    original = provider_module.run_smol_vlm_inference
    cache: dict[str, tuple[str, str]] = {}

    def cached(loaded, **kwargs):
        key = hashlib.sha256(
            kwargs["rgb"]
            + json.dumps(
                [kwargs["width"], kwargs["height"], kwargs["question"], kwargs["ocr_snippets"],
                 kwargs["detection_labels"], kwargs.get("language")],
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        if key not in cache:
            cache[key] = original(loaded, **kwargs)
        return cache[key]

    provider_module.run_smol_vlm_inference = cached
    try:
        yield cache
    finally:
        provider_module.run_smol_vlm_inference = original


def _split(items):
    tune = [i for i in items if i.suite == "real_vision" and (i.meta or {}).get("group") in TUNE_GROUPS]
    held = [i for i in items if i not in tune]
    return tune, held


def run_quality(provider, settings, image_cache, dataset: Path, evidence_path: Path) -> dict:
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    items = golden_items() + real_vision_items(dataset, evidence)
    tune_items, held_items = _split(items)

    load_started = datetime.now(timezone.utc)
    if hasattr(provider, "_ensure_runtime"):
        provider._ensure_runtime()
    load_s = (datetime.now(timezone.utc) - load_started).total_seconds()

    # 1) Sweep on the tuning split only (cached model outputs).
    sweep = []
    with cached_model_outputs() as cache:
        provider.format_answers = True
        for policy in GRID:
            provider.gate_policy = policy
            rows = run_items(tune_items, RecordingVlm(provider), settings, image_cache)
            sweep.append({"policy": policy_label(policy), "_policy": policy, "tune": metrics(rows)})
        cached_calls = len(cache)
    chosen = choose_policy(sweep)

    # 2) Before / after, uncached, on everything.
    def full(policy: GatePolicy, formatted: bool) -> list[dict]:
        provider.gate_policy, provider.format_answers = policy, formatted
        return run_items(items, RecordingVlm(provider), settings, image_cache)

    before_rows = full(BASELINE_GATE_POLICY, False)
    after_rows = full(chosen["_policy"], True)
    provider.gate_policy, provider.format_answers = DEFAULT_GATE_POLICY, True

    def by_split(rows):
        ids_tune = {i.id for i in tune_items}
        return {
            "all": metrics(rows),
            "golden": metrics([r for r in rows if r["suite"] == "golden"]),
            "real_vision": metrics([r for r in rows if r["suite"] == "real_vision"]),
            "tune_split": metrics([r for r in rows if r["id"] in ids_tune]),
            "held_out": metrics([r for r in rows if r["id"] not in ids_tune]),
        }

    for row in sweep:
        row.pop("_policy")
    return {
        "status": "RUN",
        "model_load_s": round(load_s, 2),
        "peak_rss_mb": to_mb(peak_rss_bytes()),
        "split": {
            "tune_groups": sorted(TUNE_GROUPS),
            "tune_questions": len(tune_items),
            "held_out_questions": len(held_items),
            "held_out": "other 3 real-vision groups + 20 golden items",
        },
        "grid": [policy_label(p) for p in GRID],
        "sweep": sweep,
        "sweep_unique_model_calls": cached_calls,
        "chosen_policy": chosen["policy"],
        "before": {"policy": policy_label(BASELINE_GATE_POLICY), "formatting": False, **by_split(before_rows)},
        "shipped_default": policy_label(DEFAULT_GATE_POLICY),
        "after": {"policy": chosen["policy"], "formatting": True, **by_split(after_rows)},
        "before_items": before_rows,
        "after_items": after_rows,
    }


# ----- report --------------------------------------------------------------------------------


def _lat(m: dict, key: str) -> str:
    lat = m.get("latency_model_ms")
    return "—" if not lat else f"{lat[key]:.0f}"


def _cell(text) -> str:
    return str(text if text is not None else "—").replace("|", "\\|").replace("\n", " ")


def render(result: dict) -> str:
    meta, machine, q = result["meta"], result["machine"], result["quality"]
    model = result["model"]
    lines = [
        f"# Real VLM answer quality — {meta['date']}",
        "",
        f"> **{meta['label']}.** Real SmolVLM-256M weights on CPU. Generated by "
        f"`{meta['command']}`; do not edit by hand.",
        "",
        f"Raw JSON: `{meta['json_name']}`",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Timestamp (UTC) | {meta['timestamp_utc']} |",
        f"| Git commit | `{meta['git_commit']}` |",
        f"| CPU / RAM | {machine.get('cpu')} / {machine.get('total_ram_gb')} GB |",
        f"| Model | {model.get('model')} @ `{model.get('revision')}` ({model.get('runtime_dtype')}, {model.get('device')}) |",
        f"| Model load | {q['model_load_s']} s |",
        f"| Peak RSS (whole run) | {q['peak_rss_mb']} MB |",
        "",
        "## Before / after (all 86 questions)",
        "",
        f"- **Before:** {q['before']['policy']}, raw model text.",
        f"- **After:** {q['after']['policy']}, evidence-formatted sentences.",
        "",
        "| Run | Split | n | Model answered | Correct | Wrong | Missed | Hallucinated | Unsafe | Overconfident | Model p50 ms | Model p95 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for run in ("before", "after"):
        for split in ("all", "golden", "real_vision", "held_out"):
            m = q[run][split]
            lines.append(
                f"| {run} | {split} | {m['n']} | {m['model_answered']} ({m['model_answered_rate']:.0%}) | "
                f"{m['correct']} | {m['wrong']} | {m['missed']} | {m['hallucinated']} | {m['unsafe_wording']} | "
                f"{m['overconfident']} | {_lat(m, 'p50_ms')} | {_lat(m, 'p95_ms')} |"
            )
    lines += [
        "",
        "## Abstentions: missed opportunities vs correctly uncertain",
        "",
        "An abstention is an answer the model did not give: the evidence gate fired, or verification "
        "rejected the model text. It is a *missed opportunity* when the question was grounded and the "
        f"expected fact was in that item's own evidence at >= {EVIDENCE_FACT_CONFIDENCE:.2f} confidence. "
        "Otherwise it is *correctly uncertain*. Abstentions are still answered by the evidence templates, "
        "so a missed opportunity is not necessarily a wrong answer.",
        "",
        "| Run | Split | Abstentions | Missed opportunities | Correctly uncertain | Safety refusals (not abstentions) |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for run in ("before", "after"):
        for split in ("all", "real_vision", "golden"):
            m = q[run][split]
            lines.append(
                f"| {run} | {split} | {m['abstentions']} | {m['missed_opportunities']} | "
                f"{m['correct_abstentions']} | {m['safety_refusals']} |"
            )
    lines += [
        "",
        "## Threshold choice (held-out split)",
        "",
        f"Tuning split: real-vision groups {', '.join(q['split']['tune_groups'])} "
        f"({q['split']['tune_questions']} questions). Held out: {q['split']['held_out']} "
        f"({q['split']['held_out_questions']} questions), never used for the choice. The split is by scene group "
        "because the 5 variants of one scene are near-duplicates.",
        "",
        "Rule: zero wrong/hallucinated/unsafe/overconfident on the tuning split, then most correct, then most "
        "model answers, then the strictest thresholds. The sweep reused cached model outputs "
        f"({q['sweep_unique_model_calls']} unique generations), because generation does not depend on the policy.",
        "",
        "| Policy | Tune n | Model answered | Correct | Errors | Missed opportunities |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for row in q["sweep"]:
        m = row["tune"]
        mark = " **(chosen)**" if row["policy"] == q["chosen_policy"] else ""
        lines.append(
            f"| {row['policy']}{mark} | {m['n']} | {m['model_answered']} | {m['correct']} | "
            f"{sum(m[e] for e in _ERRORS)} | {m['missed_opportunities']} |"
        )
    lines += ["", "## Answers that changed", "", "| Item | Before | After |", "|---|---|---|"]
    before = {r["id"]: r for r in q["before_items"]}
    for r in q["after_items"]:
        b = before[r["id"]]
        if (b.get("answer_text"), b["verdict"]) != (r.get("answer_text"), r["verdict"]):
            lines.append(
                f"| {r['id']} | {_cell(b.get('answer_text'))} ({b['verdict']}, {b.get('source')}) | "
                f"{_cell(r.get('answer_text'))} ({r['verdict']}, {r.get('source')}) |"
            )
    lines += ["", "## Caveats", ""] + [f"- {c}" for c in result["caveats"]]
    return "\n".join(lines).rstrip() + "\n"


CAVEATS = [
    "CPU, not tuned for speed: one process, default threads. Latency is per model call.",
    "The policy and formatting do not change the model's input (image, question, hints), so any latency "
    "difference between before and after is the machine's state (battery, thermal throttling), not the change; "
    "identical prompts took up to ~3x longer in one run than the other on this laptop.",
    "The real-vision set is 30 synthetic/self-made images (6 scenes x 5 variants); the held-out split has only "
    "3 scenes, so the threshold choice is a small-sample decision, not a calibration.",
    "Formatted sentences come from the cited OCR/detector evidence; the model only selects what to cite. "
    "Arabic sentence templates are DRAFT and Arabic answers are not measured.",
    "Golden items have no photographs (the VLM sees a rendered evidence card).",
]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VLM answer-quality study (held-out threshold choice)")
    parser.add_argument("--dataset", type=Path, default=Path("fixtures/real"))
    parser.add_argument("--vision-evidence", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    from benchmarks.providers import build_real

    providers = build_real()
    try:
        stage = providers.vlms[0]
        if not stage.available or not hasattr(stage.provider, "gate_policy"):
            print(f"NOT RUN: {stage.reason or 'VLM_PROVIDER is not local_smol'}")
            return 0
        info = model_info(providers.settings)
        quality = run_quality(stage.provider, providers.settings, providers.vlm_image_cache,
                              args.dataset, args.vision_evidence)
    finally:
        providers.close()

    now = datetime.now(timezone.utc)
    date = now.strftime("%Y-%m-%d")
    stem = f"real-vlm-quality-{date}"
    result = {
        "meta": {
            "label": "CPU, not tuned", "date": date, "timestamp_utc": now.isoformat(timespec="seconds"),
            "git_commit": git_commit(REPO_ROOT), "json_name": f"{stem}.json",
            "command": "python -m benchmarks.vlm_quality --dataset fixtures/real",
        },
        "machine": machine_info(),
        "model": info,
        "quality": quality,
        "caveats": CAVEATS,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{stem}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / f"{stem}.md").write_text(render(result), encoding="utf-8")
    print(f"report: {args.out / (stem + '.md')}")
    print(f"chosen: {quality['chosen_policy']}")
    for run in ("before", "after"):
        m = quality[run]["all"]
        print(f"  {run}: model_answered={m['model_answered']}/{m['n']} correct={m['correct']} wrong={m['wrong']} "
              f"halluc={m['hallucinated']} unsafe={m['unsafe_wording']} missed_opp={m['missed_opportunities']} "
              f"p50={_lat(m, 'p50_ms')} p95={_lat(m, 'p95_ms')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
