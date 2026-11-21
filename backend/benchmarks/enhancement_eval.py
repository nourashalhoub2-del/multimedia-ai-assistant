"""Bonus 2 — does enhancing dark/blurry frames help OCR and YOLO?

Takes the committed CLEAN fixtures (benchmarks/fixtures/real), synthetically
darkens and/or blurs them IN MEMORY, then runs OCR + detection on each degraded
frame with and without ``ImageEnhancer`` (applied only when quality flags it).
Writes a Markdown table; no images are written anywhere.

    cd backend
    python -m benchmarks.enhancement_eval --out ../docs/results/image-enhancement-2026-11-21.md

Real models are configured through the usual environment variables
(VISION_DETECTOR*, VISION_OCR*; see docs/RUNBOOK-live-vision-test.md).
A stage whose model is not configured is reported as NOT RUN.
"""

from __future__ import annotations

import argparse
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean

from PIL import Image, ImageEnhance, ImageFilter

from app.services.vision.decoder import frame_quality
from app.services.vision.enhancement import ImageEnhancer
from app.services.vision.ocr_metrics import character_error_rate
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import DetectionConfig, normalize_detections
from benchmarks.real_vision import _ocr_engine, _ocr_text, _production_decode, load_real_dataset

DEGRADATIONS = ("dark", "blur", "dark+blur")


def degrade(image: DecodedImage, kind: str) -> DecodedImage:
    img = Image.frombytes("RGB", (image.width, image.height), image.rgb)
    if "blur" in kind:
        img = img.filter(ImageFilter.GaussianBlur(radius=2.5))
    if "dark" in kind:
        img = ImageEnhance.Brightness(img).enhance(0.18)
        img = ImageEnhance.Contrast(img).enhance(0.6)
    return DecodedImage(img.width, img.height, img.tobytes())


def _detect(detector, image: DecodedImage, threshold: float) -> tuple[set[str], int, float]:
    started = time.perf_counter()
    raw = detector.detect(image)
    ms = (time.perf_counter() - started) * 1000.0
    dets = normalize_detections(raw, allowed_labels=detector.labels, width=image.width, height=image.height,
                                config=DetectionConfig(min_confidence=threshold))
    return {d.label for d in dets}, len(dets), ms


def _ocr(engine, image: DecodedImage, language: str, threshold: float, expected: str) -> tuple[float, float]:
    started = time.perf_counter()
    text = _ocr_text(engine, image, language, threshold)
    ms = (time.perf_counter() - started) * 1000.0
    return character_error_rate(reference=expected, hypothesis=text), ms


def run(providers, dataset: Path) -> dict:
    root, items = load_real_dataset(dataset)
    clean = [i for i in items if i["degradation"] == "clean"]
    enhancer = ImageEnhancer()
    settings = providers.settings
    detector = providers.detector.provider if providers.detector.available else None
    rows: list[dict] = []
    engines: dict[str, tuple[object | None, str | None]] = {}
    for item in clean:
        base = _production_decode(root / item["file"])
        for kind in DEGRADATIONS:
            frame = degrade(base, kind)
            quality = frame_quality(frame)
            started = time.perf_counter()
            enhanced, label = enhancer.apply(frame, quality.issues)
            enhance_ms = (time.perf_counter() - started) * 1000.0
            row: dict = {"id": item["id"], "kind": kind, "issues": list(quality.issues), "label": label,
                         "enhance_ms": enhance_ms}
            if detector is not None:
                expected = set(item["expected_objects"])
                for tag, img in (("orig", frame), ("enh", enhanced)):
                    labels, count, ms = _detect(detector, img, settings.vision_detection_min_confidence)
                    row[f"det_{tag}_count"] = count
                    row[f"det_{tag}_hits"] = len(expected & labels)
                    row[f"det_{tag}_ms"] = ms
                row["det_expected"] = len(expected)
            if item["expected_text"] and item["language"]:
                lang = item["language"]
                if lang not in engines:
                    engines[lang] = _ocr_engine(lang, providers)
                engine, reason = engines[lang]
                if engine is not None:
                    for tag, img in (("orig", frame), ("enh", enhanced)):
                        cer, ms = _ocr(engine, img, lang, settings.vision_ocr_min_confidence, item["expected_text"])
                        row[f"cer_{tag}"] = cer
                        row[f"ocr_{tag}_ms"] = ms
                else:
                    row["ocr_reason"] = reason
            rows.append(row)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "machine": f"{platform.system()} {platform.release()}, {platform.processor() or platform.machine()}",
        "detector": providers.detector.describe(),
        "ocr": providers.ocr.describe(),
        "ocr_engines": {k: ("RUN" if v[0] is not None else f"NOT RUN ({v[1]})") for k, v in engines.items()},
        "rows": rows,
    }


def _avg(values: list[float]) -> str:
    return f"{mean(values):.3f}" if values else "—"


def _ms(values: list[float]) -> str:
    return f"{mean(values):.0f}" if values else "—"


def render(result: dict) -> str:
    rows = result["rows"]
    lines = [
        "# Image enhancement evaluation — 2026-11-21",
        "",
        f"Generated {result['generated_at']} on {result['machine']} by `backend/benchmarks/enhancement_eval.py`.",
        "",
        "Method: each committed **clean** fixture is darkened (brightness ×0.18, contrast ×0.6) and/or blurred",
        "(Gaussian r=2.5) in memory. OCR and detection run on the degraded frame (`orig`) and on the copy",
        "produced by `ImageEnhancer` (`enh`), which changes a frame only when quality flags it",
        "(dark/low contrast → CLAHE+gamma, blurry → unsharp). No images are written.",
        "",
        f"- Detector: {result['detector'].get('status')} — {result['detector'].get('provider') or result['detector'].get('reason') or ''}",
        f"- OCR: {result['ocr'].get('status')}; engines per language: {result['ocr_engines'] or 'none needed'}",
        "",
        "## Summary by degradation",
        "",
        "| Degradation | Frames | Enhanced (flagged) | OCR CER orig | OCR CER enh | OCR frames | Det. hits orig | Det. hits enh | Det. count orig | Det. count enh | Enhance ms | Det ms orig/enh | OCR ms orig/enh |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for kind in DEGRADATIONS:
        group = [r for r in rows if r["kind"] == kind]
        ocr_rows = [r for r in group if "cer_orig" in r]
        det_rows = [r for r in group if "det_orig_count" in r]
        enhanced = sum(1 for r in group if r["label"])
        expected = sum(r["det_expected"] for r in det_rows)
        lines.append(
            f"| {kind} | {len(group)} | {enhanced} | {_avg([r['cer_orig'] for r in ocr_rows])} | "
            f"{_avg([r['cer_enh'] for r in ocr_rows])} | {len(ocr_rows)} | "
            f"{sum(r['det_orig_hits'] for r in det_rows)}/{expected} | {sum(r['det_enh_hits'] for r in det_rows)}/{expected} | "
            f"{sum(r['det_orig_count'] for r in det_rows)} | {sum(r['det_enh_count'] for r in det_rows)} | "
            f"{_ms([r['enhance_ms'] for r in group])} | "
            f"{_ms([r['det_orig_ms'] for r in det_rows])}/{_ms([r['det_enh_ms'] for r in det_rows])} | "
            f"{_ms([r['ocr_orig_ms'] for r in ocr_rows])}/{_ms([r['ocr_enh_ms'] for r in ocr_rows])} |"
        )
    lines += [
        "",
        "CER: lower is better (0 = exact). Det. hits = expected labels found (image-level presence).",
        "Det. count = all detections above threshold (more is not automatically better).",
        "",
        "## Per frame",
        "",
        "| Fixture | Degradation | Quality flags | Enhancement | CER orig → enh | Hits orig → enh | Count orig → enh |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        cer = f"{r['cer_orig']:.3f} → {r['cer_enh']:.3f}" if "cer_orig" in r else (r.get("ocr_reason") or "—")
        hits = f"{r['det_orig_hits']} → {r['det_enh_hits']} / {r['det_expected']}" if "det_orig_count" in r else "—"
        count = f"{r['det_orig_count']} → {r['det_enh_count']}" if "det_orig_count" in r else "—"
        lines.append(f"| {r['id']} | {r['kind']} | {', '.join(r['issues']) or '—'} | {r['label'] or 'none'} | {cer} | {hits} | {count} |")
    lines += [
        "",
        "## Limits",
        "",
        "- Synthetic degradations of a small self-made fixture set; real low-light camera noise and motion blur differ.",
        "- Single run per frame; timings are indicative CPU numbers, not a latency guarantee.",
        "- Enhancement changes only the copy used for OCR/detection; quality warnings are still reported to the user.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=Path("fixtures/real"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    from benchmarks.providers import build_real

    providers = build_real()
    try:
        result = run(providers, args.dataset)
    finally:
        providers.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render(result), encoding="utf-8")
    print(f"wrote {args.out} ({len(result['rows'])} frames)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
