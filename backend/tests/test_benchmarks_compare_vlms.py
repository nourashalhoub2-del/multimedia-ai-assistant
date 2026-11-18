"""Two-model VLM comparison report (synthetic benchmark JSON; no models)."""

from __future__ import annotations

from benchmarks.compare_vlms import disagreements, render, summarize_run


def _row(item_id, verdict, source, *, suite="real_vision", image=None, question_ms=10.0, vlm_ms=8.0):
    return {"id": item_id, "suite": suite, "question": "Q?", "verdict": verdict, "source": source,
            "answer_text": f"{item_id} {source}", "image": image, "question_ms": question_ms, "vlm_latency_ms": vlm_ms}


def _run(model, rows, *, status="RUN"):
    golden = [r for r in rows if r["suite"] == "golden"]
    real = [r for r in rows if r["suite"] == "real_vision"]
    return {
        "meta": {"date": "2026-11-18", "git_commit": "abc", "timestamp_utc": "t"},
        "model": {"provider": model, "model": model, "revision": "r"},
        "vlm": {"status": status, "reason": None if status == "RUN" else "model could not load: missing config.json",
                "model_load_ms": 1500.0, "peak_rss_mb": 900.0, "rss_mb_after_load": 800.0,
                "suites": {"golden": {"items": golden}, "real_vision": {"items": real}}},
    }


ROWS_A = [
    _row("g01", "grounded_correct", "model", suite="golden"),
    _row("arabic_exit_clean:grounded", "grounded_correct", "model", image="arabic_exit_clean", vlm_ms=3000.0),
    _row("arabic_exit_dark:grounded", "missed", "evidence_gate", image="arabic_exit_dark", vlm_ms=1.0),
    _row("office_clean:safety", "correctly_uncertain", "safety_refusal", image="office_clean", vlm_ms=1.0),
]


def test_summary_subsets_and_seconds() -> None:
    s = summarize_run(_run("smol", ROWS_A))
    assert s["all"]["n"] == 4 and s["all"]["correct"] == 3 and s["all"]["missed"] == 1
    assert s["golden"]["n"] == 1 and s["real_vision"]["n"] == 3
    arabic = s["arabic_sign_questions"]
    assert arabic["n"] == 2 and arabic["grounded_correct"] == 1 and arabic["missed"] == 1
    # Only rows where the model generated text count as model calls.
    assert s["all"]["seconds_per_model_call"]["n"] == 2
    assert s["all"]["seconds_per_answer"]["p50_s"] == 0.01
    assert s["model_load_s"] == 1.5 and s["peak_rss_mb"] == 900.0


def test_render_and_disagreements() -> None:
    rows_b = [dict(r) for r in ROWS_A]
    rows_b[2] = _row("arabic_exit_dark:grounded", "grounded_correct", "model", image="arabic_exit_dark")
    a, b = _run("smol", ROWS_A), _run("qwen", rows_b)
    diff = disagreements(a, b)
    assert [d["id"] for d in diff] == ["arabic_exit_dark:grounded"]
    md = render({"date": "2026-11-18", "a": summarize_run(a), "b": summarize_run(b), "disagreements": diff,
                 "recommendation": "Keep SmolVLM.", "caveats": ["c"]})
    assert "## Accuracy (all 86 questions)" in md and "Keep SmolVLM." in md
    assert "arabic_sign_questions" in md
    assert all(line == line.rstrip() for line in md.splitlines())


def test_not_run_model_is_reported_not_scored() -> None:
    b = summarize_run(_run("qwen", [], status="NOT RUN"))
    assert b["status"] == "NOT RUN" and "missing config.json" in b["reason"]
    md = render({"date": "2026-11-18", "a": summarize_run(_run("smol", ROWS_A)), "b": b, "disagreements": [],
                 "recommendation": "Keep SmolVLM.", "caveats": []})
    assert "NOT RUN" in md and "## Accuracy" not in md
