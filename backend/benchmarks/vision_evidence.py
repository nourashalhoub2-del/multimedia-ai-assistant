"""Capture real detector + OCR evidence over the fixture set (input for the VLM benchmark).

The real VLM benchmark needs the evidence the production vision providers
produce for each fixture image. PaddleOCR and the VLM runtime cannot share one
Windows process reliably (see ``run.run_real_vision_baseline``), so this step
runs once in the vision environment and writes plain JSON:

    python -m benchmarks.vision_evidence --dataset fixtures/real --out benchmarks/data/real_vision_evidence.json

It uses the production decode/preprocessing plan, detector and OCR
normalisation, and frame-quality signals, i.e. what ``VisionPipeline`` stores
as ``FrameEvidence``. Only labels, text, confidences, normalised boxes and
model versions are written; no image data and no local paths.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.services.vision.decoder import frame_quality
from app.services.vision.providers import DetectionConfig, OcrConfig, normalize_detections, normalize_ocr
from benchmarks.real_vision import _ocr_engine, _production_decode, load_real_dataset
from benchmarks.sysinfo import git_commit

SCHEMA_VERSION = 1
REPO_ROOT = Path(__file__).resolve().parents[2]


def _box(bbox) -> list[float]:
    return [round(bbox.x_min, 4), round(bbox.y_min, 4), round(bbox.x_max, 4), round(bbox.y_max, 4)]


def capture(providers, dataset: Path) -> dict:
    """Run detector + OCR over every labelled image; NOT RUN stages are recorded, not faked."""
    root, items = load_real_dataset(dataset)
    settings = providers.settings
    detector = providers.detector.provider if providers.detector.available else None
    det_config = DetectionConfig(min_confidence=settings.vision_detection_min_confidence)
    ocr_threshold = settings.vision_ocr_min_confidence
    engines: dict[str, object] = {}
    ocr_reasons: dict[str, str] = {}
    for language in ("en", "ar"):
        engine, reason = _ocr_engine(language, providers)
        if engine is not None:
            engines[language] = engine
        else:
            ocr_reasons[language] = reason or "unavailable"

    images = []
    for item in items:
        decoded = _production_decode(root / item["file"])
        quality = frame_quality(decoded)
        row: dict = {
            "id": item["id"],
            "file": item["file"],
            "quality_issues": list(quality.issues) if quality is not None else [],
            "detection_status": "ok" if detector is not None else "unavailable",
            "detections": [],
            "ocr_status": "unavailable",
            "ocr_language": None,
            "ocr_lines": [],
        }
        if detector is not None:
            raw = detector.detect(decoded)
            for det in normalize_detections(
                raw, allowed_labels=detector.labels, width=decoded.width, height=decoded.height, config=det_config
            ):
                row["detections"].append(
                    {"label": det.label, "confidence": round(det.confidence, 4), "bbox": _box(det.bbox)}
                )
        # Production runs OCR in the configured language on every frame; the
        # fixture label says which recogniser a sign needs (English by default).
        language = item.get("language") or "en"
        engine = engines.get(language)
        if engine is not None:
            row["ocr_status"] = "ok"
            row["ocr_language"] = language
            raw_lines = engine.read(decoded, frozenset({language}))
            for line in normalize_ocr(
                raw_lines,
                width=decoded.width,
                height=decoded.height,
                config=OcrConfig(min_confidence=ocr_threshold, languages=frozenset({language})),
            ):
                row["ocr_lines"].append(
                    {
                        "text": line.text,
                        "confidence": round(line.confidence, 4),
                        "language": line.language,
                        "bbox": _box(line.bbox),
                    }
                )
        images.append(row)

    return {
        "schema_version": SCHEMA_VERSION,
        "description": (
            "Real detector/OCR outputs on benchmarks/fixtures/real (production preprocessing). "
            "Input to the real VLM answer benchmark; contains no image data."
        ),
        "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_commit(REPO_ROOT),
        "detector": {
            "status": "RUN" if detector is not None else "NOT RUN",
            "provider": providers.detector.name,
            "model_version": providers.detector.model_version,
            "min_confidence": settings.vision_detection_min_confidence,
            "reason": providers.detector.reason,
        },
        "ocr": {
            "status": "RUN" if engines else "NOT RUN",
            "model_versions": {lang: getattr(e, "model_version", None) for lang, e in engines.items()},
            "min_confidence": ocr_threshold,
            "not_run": ocr_reasons,
        },
        "images": images,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=Path("fixtures/real"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    from benchmarks.providers import build_real

    providers = build_real()
    try:
        result = capture(providers, args.dataset)
    finally:
        providers.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"evidence: {args.out}")
    print(f"  detector: {result['detector']['status']} {result['detector'].get('model_version') or result['detector'].get('reason')}")
    print(f"  ocr: {result['ocr']['status']} {result['ocr']['model_versions'] or result['ocr']['not_run']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
