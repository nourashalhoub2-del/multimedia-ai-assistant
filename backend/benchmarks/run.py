"""CLI: ``python -m benchmarks.run --providers mock|real --out ../docs/results/`` (from backend/)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from benchmarks.accuracy import run_accuracy_for
from benchmarks.fixtures import speed_images
from benchmarks.metrics import summarize_latencies
from benchmarks.providers import build_mock, build_real
from benchmarks.report import render_markdown
from benchmarks.retrieval import run_retrieval, run_time_retrieval
from benchmarks.real_vision import model_asset_inventory, render_real_vision_markdown, run_real_vision
from benchmarks.speed import run_speed
from benchmarks.sysinfo import git_commit, machine_info, peak_rss_bytes, to_mb

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO_ROOT / "docs" / "results"

CAVEATS = [
    "Speed numbers are wall-clock on the machine above, single process, no concurrent load; "
    "they are not a real-time claim.",
    "Golden-set evidence is structured (labels/OCR text), so answer accuracy measures the "
    "answer stage (grounding, uncertainty, hallucination), not detector or OCR accuracy.",
    "The golden set is English only (20 items); Arabic answers are not covered.",
    "Time retrieval uses structured timeline observations, so it measures the question router "
    "and memory query, not detector accuracy.",
    "Retrieval queries are synthetic perturbations of synthetic/fixture images; recall on "
    "real camera footage may differ.",
    "STT is timed on synthetic non-speech audio (no word error rate).",
]


def run(providers_mode: str, out_dir: Path, iterations: int) -> tuple[Path, Path, dict]:
    providers = build_mock() if providers_mode == "mock" else build_real()
    try:
        accuracy = [run_accuracy_for(stage, providers) for stage in providers.vlms]
        speed_rows, _ = run_speed(providers, iterations)
        # VLM speed comes from the accuracy run (one call per golden question).
        primary = accuracy[0]
        vlm_stage = providers.vlms[0]
        vlm_row = {"stage": "vlm", "provider": vlm_stage.name, "note": vlm_stage.note,
                   "peak_rss_mb_after": to_mb(peak_rss_bytes())}
        if primary["status"] == "RUN" and primary.get("vlm_latency"):
            vlm_row.update(status="RUN", **primary["vlm_latency"])
            vlm_row["note"] = (vlm_row["note"] or "") + "; one call per golden question"
        else:
            vlm_row.update(status="NOT RUN", reason=primary.get("reason") or "no VLM calls")
        q_row = {"stage": "question_end_to_end", "provider": vlm_stage.name,
                 "note": "QuestionService.answer_question incl. retrieval (no STT/TTS)",
                 "peak_rss_mb_after": to_mb(peak_rss_bytes())}
        if primary["status"] == "RUN" and primary.get("question_latency"):
            q_row.update(status="RUN", **primary["question_latency"])
        else:
            q_row.update(status="NOT RUN", reason=primary.get("reason"))
        insert_at = next(i for i, r in enumerate(speed_rows) if r["stage"] == "stt")
        speed_rows[insert_at:insert_at] = [vlm_row, q_row]

        search = run_retrieval(providers.embedding)
        time_search = run_time_retrieval()
        models = [s.describe() for s in providers.stages()]
    finally:
        providers.close()

    now = datetime.now(timezone.utc)
    date = now.strftime("%Y-%m-%d")
    stem = "benchmark-mock-baseline" if providers_mode == "mock" else f"benchmark-real-{date}"
    result = {
        "meta": {
            "providers": providers_mode,
            "label": "MOCK BASELINE — not real model results" if providers_mode == "mock" else "real providers",
            "date": date,
            "timestamp_utc": now.isoformat(timespec="seconds"),
            "git_commit": git_commit(REPO_ROOT),
            "iterations": iterations,
            "speed_images": len(speed_images()),
            "peak_rss_mb": to_mb(peak_rss_bytes()),
            "json_name": f"{stem}.json",
        },
        "machine": machine_info(),
        "models": models,
        "speed": speed_rows,
        "search_quality": search,
        "time_retrieval": time_search,
        "answer_accuracy": accuracy,
        "caveats": CAVEATS,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{stem}.json"
    md_path = out_dir / f"{stem}.md"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(result), encoding="utf-8")
    return md_path, json_path, result


def run_real_vision_baseline(out_dir: Path, dataset: Path, stages: set[str]) -> tuple[Path, Path, dict]:
    """Run only the requested real vision stages over a labelled image dataset."""
    if {"ocr", "embedding"} <= stages:
        # On Windows, Paddle may load an Intel runtime DLL that prevents a later
        # PyTorch import (WinError 127). Preloading PyTorch is safe and lets the
        # two documented CPU providers coexist in this benchmark process.
        try:
            import torch  # noqa: F401
        except ImportError:
            pass  # the embedding stage will report NOT RUN through its provider
    providers = build_real()
    try:
        result = run_real_vision(providers, dataset, stages)
        models = [stage.describe() for stage in (providers.detector, providers.ocr, providers.embedding)]
        assets = model_asset_inventory(providers.settings)
        ocr = result.get("ocr", {})
        if ocr.get("status") == "RUN" and ocr.get("model_versions"):
            models[1]["model_version"] = "; ".join(ocr["model_versions"])
    finally:
        providers.close()

    now = datetime.now(timezone.utc)
    date = now.strftime("%Y-%m-%d")
    stem = f"real-vision-baseline-{date}"
    result.update(
        meta={
            "providers": "real",
            "label": "CPU, not tuned",
            "date": date,
            "timestamp_utc": now.isoformat(timespec="seconds"),
            "git_commit": git_commit(REPO_ROOT),
            "peak_rss_mb": to_mb(peak_rss_bytes()),
            "json_name": f"{stem}.json",
            "command": "python -m benchmarks.run --providers real --stages detection,ocr,embedding --dataset fixtures/real",
        },
        machine=machine_info(),
        models=models,
        model_assets=assets,
        caveats=[
            "CPU, not tuned: one process, no concurrent load, and no throughput claim.",
            "The 30-image set is deliberately small and synthetic/self-made; it contains no people or faces.",
            "Detection uses image-level label presence, not bounding-box IoU, because the fixture labels are class-level.",
            "Embedding relevance is scene-group relevance across clean and degraded variants.",
            "OCR preprocessing measures the production orientation/resize plan, not unimplemented enhancement algorithms.",
        ],
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{stem}.json"
    md_path = out_dir / f"{stem}.md"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_real_vision_markdown(result), encoding="utf-8")
    return md_path, json_path, result


VLM_CAVEATS = [
    "CPU, not tuned: one process, no concurrent load, default thread count, no throughput claim.",
    "Golden items have no photographs: the VLM sees a rendered card (OCR text on grey, or blank grey), "
    "so the golden suite measures grounding/uncertainty/safety behaviour, not visual recognition.",
    "Real-vision evidence is what the real YOLO11n + PaddleOCR produced for each fixture "
    "(data/real_vision_evidence.json); detector/OCR misses (e.g. YOLO11n has no 'door' class) "
    "limit what a grounded answer may say.",
    "The real-vision set is 30 synthetic/self-made images (6 scenes x 5 variants) with no people or faces; "
    "results on real camera footage may differ.",
    "All questions are in English; Arabic answers are not certified and are not measured here.",
    "Answers produced by evidence templates (evidence gate, rejected model output, safety refusal) are "
    "counted in accuracy but attributed separately; see 'Who produced the answer'.",
    "Peak RSS is the whole benchmark process (Python, FastAPI services, model), not the model alone.",
]


def run_real_vlm_baseline(out_dir: Path, dataset: Path, evidence: Path) -> tuple[Path, Path, dict]:
    """Golden + real-vision answer accuracy, latency and RAM for the configured real VLM."""
    from benchmarks.vlm_accuracy import model_info, render_vlm_markdown, run_vlm_benchmark

    providers = build_real()
    try:
        stage = providers.vlms[0]
        info = model_info(providers.settings)
        bench = run_vlm_benchmark(stage, providers, dataset, evidence)
    finally:
        providers.close()

    now = datetime.now(timezone.utc)
    date = now.strftime("%Y-%m-%d")
    stem = f"real-vlm-baseline-{date}"
    result = {
        "meta": {
            "providers": "real",
            "label": "CPU, not tuned",
            "date": date,
            "timestamp_utc": now.isoformat(timespec="seconds"),
            "git_commit": git_commit(REPO_ROOT),
            "json_name": f"{stem}.json",
            "command": "python -m benchmarks.run --providers real --stages vlm --dataset fixtures/real",
            "evidence_file": evidence.name,
        },
        "machine": machine_info(),
        "model": info,
        "vlm": bench,
        "caveats": VLM_CAVEATS,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / f"{stem}.json"
    md_path = out_dir / f"{stem}.md"
    json_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_vlm_markdown(result), encoding="utf-8")
    return md_path, json_path, result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ViewSense speed / search quality / answer accuracy harness")
    parser.add_argument("--providers", choices=("mock", "real"), default="mock")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory (default: docs/results)")
    parser.add_argument("--iterations", type=int, default=10, help="speed loops over the image/audio set")
    parser.add_argument(
        "--stages",
        help="comma-separated real stages: detection,ocr,embedding, or vlm (answer benchmark) on its own",
    )
    parser.add_argument(
        "--vision-evidence",
        type=Path,
        help="real detector/OCR evidence JSON for --stages vlm (default: benchmarks/data/real_vision_evidence.json)",
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        help="labelled real-vision dataset directory (for example fixtures/real)",
    )
    args = parser.parse_args(argv)
    if args.iterations < 1:
        parser.error("--iterations must be >= 1")
    logging.basicConfig(level=logging.WARNING)

    if args.stages or args.dataset:
        if args.providers != "real" or not args.stages or args.dataset is None:
            parser.error("--stages and --dataset must be used together with --providers real")
        stages = {item.strip() for item in args.stages.split(",") if item.strip()}
        unknown = stages - {"detection", "ocr", "embedding", "vlm"}
        if unknown:
            parser.error(f"unknown vision stages: {','.join(sorted(unknown))}")
        if "vlm" in stages:
            if stages != {"vlm"}:
                parser.error("--stages vlm runs on its own (vision evidence comes from --vision-evidence)")
            from benchmarks.vlm_accuracy import DEFAULT_EVIDENCE

            evidence = args.vision_evidence or DEFAULT_EVIDENCE
            md_path, json_path, result = run_real_vlm_baseline(args.out, args.dataset, evidence)
            print(f"report: {md_path}")
            print(f"raw:    {json_path}")
            bench = result["vlm"]
            if bench["status"] != "RUN":
                print(f"  vlm NOT RUN: {bench.get('reason')}")
                return 0
            lat = bench["latency_model_ms"] or {}
            print(f"  model load={bench['model_load_ms']}ms peak_rss={bench['peak_rss_mb']}MB "
                  f"model p50={lat.get('p50_ms')}ms p95={lat.get('p95_ms')}ms")
            for name, suite in bench["suites"].items():
                if suite["status"] == "RUN":
                    sm = suite["summary"]
                    print(f"  {name}: accuracy={sm['accuracy']} {sm['counts']} sources={sm['sources']}")
                else:
                    print(f"  {name}: NOT RUN: {suite.get('reason')}")
            return 0
        md_path, json_path, result = run_real_vision_baseline(args.out, args.dataset, stages)
        print(f"report: {md_path}")
        print(f"raw:    {json_path}")
        for row in result["speed"]:
            if row["status"] == "RUN":
                print(f"  {row['stage']:<20} p50={row['p50_ms']}ms p95={row['p95_ms']}ms max={row['max_ms']}ms")
            else:
                print(f"  {row['stage']:<20} NOT RUN: {row.get('reason')}")
        return 0

    md_path, json_path, result = run(args.providers, args.out, args.iterations)
    print(f"report: {md_path}")
    print(f"raw:    {json_path}")
    for row in result["speed"]:
        if row["status"] == "RUN":
            print(f"  {row['stage']:<20} p50={row['p50_ms']}ms p95={row['p95_ms']}ms max={row['max_ms']}ms")
        else:
            print(f"  {row['stage']:<20} NOT RUN: {row.get('reason')}")
    s = result["search_quality"]
    if s["status"] == "RUN":
        print(f"  search: recall@1={s['recall_at_1']} recall@5={s['recall_at_5']} mrr={s['mrr']}")
    else:
        print(f"  search: NOT RUN: {s.get('reason')}")
    t = result["time_retrieval"]
    print(f"  time retrieval: recall@1={t['recall_at_1']} recall@5={t['recall_at_5']} mrr={t['mrr']} empty_correct={t['empty_correct']}")
    for a in result["answer_accuracy"]:
        if a["status"] == "RUN":
            sm = a["summary"]
            print(f"  answers[{a['provider']}]: accuracy={sm['accuracy']} hallucination={sm['hallucination_rate']} {sm['counts']}")
        else:
            print(f"  answers[{a['provider']}]: NOT RUN: {a.get('reason')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
