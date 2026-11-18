"""Real-model evaluation over the committed people-free vision fixture set."""

from __future__ import annotations

import json
import hashlib
import os
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

from app.services.vision.decoder import PillowDecoder
from app.services.vision.image_validation import validate_image
from app.services.vision.ocr_metrics import normalize_for_cer, ocr_lines_to_text
from app.services.vision.preprocessing import DecodedImage, plan_preprocessing
from app.services.vision.providers import DetectionConfig, OcrConfig, normalize_detections, normalize_ocr
from benchmarks.metrics import mean_reciprocal_rank, recall_at_k, summarize_latencies
from benchmarks.sysinfo import peak_rss_bytes, to_mb


def model_asset_inventory(settings) -> list[dict[str, Any]]:
    """Content hashes and upstream revisions, without exposing local paths."""
    candidates = [
        ("YOLO11n ONNX", settings.vision_detector_model_path, "Ultralytics assets v8.3.0"),
        ("OpenAI ViT-B/32", settings.embedding_model_path, "OpenAI 40d365715913c9da"),
        ("PP-OCRv5_mobile_det", os.environ.get("VIEWSENSE_REAL_OCR_DET_DIR", ""), "HF 0d63e78e2b680928"),
        ("en_PP-OCRv5_mobile_rec", os.environ.get("VIEWSENSE_REAL_OCR_REC_DIR", ""), "HF 267c36e24c331595"),
        ("arabic_PP-OCRv5_mobile_rec", os.environ.get("VIEWSENSE_REAL_OCR_AR_REC_DIR", ""), "HF 33d91636a65dca87"),
        ("PP-LCNet_x1_0_textline_ori", os.environ.get("VIEWSENSE_REAL_OCR_TEXTLINE_DIR", ""), "HF cd237a44b0e359d4"),
    ]
    inventory = []
    for name, raw_path, revision in candidates:
        if not raw_path:
            continue
        path = Path(raw_path)
        if path.is_dir():
            path = path / "inference.pdiparams"
        if not path.is_file():
            continue
        hasher = hashlib.sha256()
        with path.open("rb") as asset_file:
            for chunk in iter(lambda: asset_file.read(1024 * 1024), b""):
                hasher.update(chunk)
        digest = hasher.hexdigest()
        inventory.append(
            {"name": name, "file": path.name, "revision": revision, "sha256": digest, "bytes": path.stat().st_size}
        )
    return inventory


def load_real_dataset(path: Path) -> tuple[Path, list[dict[str, Any]]]:
    # CLI paths are benchmark-relative so the documented ``fixtures/real``
    # works when invoked from ``backend/``.
    candidate = path
    if not candidate.is_absolute() and not candidate.exists():
        candidate = Path(__file__).resolve().parent / candidate
    root = candidate.resolve()
    manifest = root / "labels.json"
    if not manifest.is_file():
        raise ValueError(f"dataset has no labels.json: {path}")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    images = payload.get("images")
    if not isinstance(images, list) or not (20 <= len(images) <= 40):
        raise ValueError("real dataset must contain 20-40 labelled images")
    required = {"id", "file", "group", "degradation", "expected_objects", "expected_text", "language", "text_query"}
    seen: set[str] = set()
    for item in images:
        if not isinstance(item, dict) or not required <= set(item):
            raise ValueError("dataset label entry is malformed")
        if item["id"] in seen or not (root / item["file"]).is_file():
            raise ValueError("dataset IDs must be unique and every image file must exist")
        seen.add(item["id"])
    return root, images


def _production_decode(path: Path) -> DecodedImage:
    data = path.read_bytes()
    plan = plan_preprocessing(validate_image(data), max_side=1280)
    return PillowDecoder().decode(data, plan)


def _raw_decode(path: Path) -> DecodedImage:
    # Deliberately ignores EXIF orientation and production resize planning.
    with Image.open(path) as image:
        rgb = image.convert("RGB")
        return DecodedImage(rgb.width, rgb.height, rgb.tobytes())


def _stage_row(stage: str, provider: str, samples: list[float] | None, reason: str | None = None) -> dict:
    row: dict[str, Any] = {"stage": stage, "provider": provider, "peak_rss_mb_after": to_mb(peak_rss_bytes())}
    if samples:
        row.update(status="RUN", **summarize_latencies(samples))
    else:
        row.update(status="NOT RUN", reason=reason or "no samples")
    return row


def _presence_metrics(expected: dict[str, set[str]], predicted: dict[str, set[str]]) -> dict[str, dict[str, float | int | None]]:
    labels = sorted(set().union(*expected.values(), *predicted.values()))
    metrics: dict[str, dict[str, float | int | None]] = {}
    for label in labels:
        tp = sum(label in expected[key] and label in predicted[key] for key in expected)
        fp = sum(label not in expected[key] and label in predicted[key] for key in expected)
        fn = sum(label in expected[key] and label not in predicted[key] for key in expected)
        metrics[label] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(tp / (tp + fp), 4) if tp + fp else None,
            "recall": round(tp / (tp + fn), 4) if tp + fn else None,
        }
    return metrics


def run_detection(stage, settings, root: Path, items: list[dict]) -> tuple[dict, dict]:
    if not stage.available:
        reason = stage.reason or "detector weights/runtime missing"
        return _stage_row("detection", stage.name, None, reason), {"status": "NOT RUN", "reason": reason}
    detector = stage.provider
    threshold = settings.vision_detection_min_confidence
    config = DetectionConfig(min_confidence=threshold)
    samples: list[float] = []
    expected: dict[str, set[str]] = {}
    predicted: dict[str, set[str]] = {}
    details = []
    for item in items:
        image = _production_decode(root / item["file"])
        started = time.perf_counter()
        raw = detector.detect(image)
        samples.append((time.perf_counter() - started) * 1000.0)
        detections = normalize_detections(
            raw, allowed_labels=detector.labels, width=image.width, height=image.height, config=config
        )
        exp = set(item["expected_objects"])
        got = {d.label for d in detections}
        expected[item["id"]] = exp
        predicted[item["id"]] = got
        details.append({"id": item["id"], "expected": sorted(exp), "predicted": sorted(got)})
    result = {
        "status": "RUN",
        "provider": stage.name,
        "model_version": stage.model_version,
        "threshold": threshold,
        "scoring": "image-level label presence (one TP/FP/FN opportunity per image and label)",
        "per_label": _presence_metrics(expected, predicted),
        "items": details,
    }
    return _stage_row("detection", stage.name, samples), result


def _ocr_engine(language: str, providers):
    if language == providers.settings.vision_ocr_language and providers.ocr.available:
        return providers.ocr.provider, None
    from app.services.vision.adapters import PaddleOcrEngine

    det = os.environ.get("VIEWSENSE_REAL_OCR_DET_DIR", "").strip()
    rec_var = "VIEWSENSE_REAL_OCR_AR_REC_DIR" if language == "ar" else "VIEWSENSE_REAL_OCR_REC_DIR"
    rec = os.environ.get(rec_var, "").strip()
    ori = os.environ.get("VIEWSENSE_REAL_OCR_TEXTLINE_DIR", "").strip() or None
    if not det or not rec:
        return None, f"{rec_var} or VIEWSENSE_REAL_OCR_DET_DIR is not set"
    try:
        return PaddleOcrEngine(
            language=language,
            det_model_dir=det,
            rec_model_dir=rec,
            textline_orientation_model_dir=ori,
            enable_mkldnn=False,
        ), None
    except Exception as exc:  # provider maps runtime/model failures to a stable type/reason
        return None, f"provider unavailable: {getattr(exc, 'reason', type(exc).__name__)}"


def _ocr_text(engine, image: DecodedImage, language: str, threshold: float) -> str:
    raw = engine.read(image, frozenset({language}))
    lines = normalize_ocr(
        raw,
        width=image.width,
        height=image.height,
        config=OcrConfig(min_confidence=threshold, languages=frozenset({language})),
    )
    return ocr_lines_to_text(lines)


def _aggregate_cer(rows: list[dict], key: str) -> float | None:
    edits = chars = 0.0
    for row in rows:
        reference = normalize_for_cer(row["expected"])
        chars += len(reference)
        edits += row[key] * len(reference)
    return round(edits / chars, 4) if chars else None


def run_ocr(providers, root: Path, items: list[dict]) -> tuple[dict, dict]:
    threshold = providers.settings.vision_ocr_min_confidence
    samples: list[float] = []
    language_results: dict[str, dict] = {}
    versions: list[str] = []
    unavailable: list[str] = []
    for language in ("en", "ar"):
        engine, reason = _ocr_engine(language, providers)
        language_items = [item for item in items if item["language"] == language and item["expected_text"]]
        if engine is None:
            language_results[language] = {"status": "NOT RUN", "reason": reason}
            unavailable.append(f"{language}: {reason}")
            continue
        versions.append(engine.model_version)
        rows = []
        for item in language_items:
            path = root / item["file"]
            decoded = _production_decode(path)
            started = time.perf_counter()
            with_text = _ocr_text(engine, decoded, language, threshold)
            samples.append((time.perf_counter() - started) * 1000.0)
            without_text = _ocr_text(engine, _raw_decode(path), language, threshold)
            expected = item["expected_text"]
            from app.services.vision.ocr_metrics import character_error_rate

            rows.append(
                {
                    "id": item["id"],
                    "degradation": item["degradation"],
                    "expected": expected,
                    "with_preprocessing": with_text,
                    "without_preprocessing": without_text,
                    "cer_with": character_error_rate(reference=expected, hypothesis=with_text),
                    "cer_without": character_error_rate(reference=expected, hypothesis=without_text),
                }
            )
        degraded = [row for row in rows if row["degradation"] != "clean"]
        cer_with = _aggregate_cer(rows, "cer_with")
        degraded_with = _aggregate_cer(degraded, "cer_with")
        degraded_without = _aggregate_cer(degraded, "cer_without")
        language_results[language] = {
            "status": "RUN",
            "model_version": engine.model_version,
            "cer": cer_with,
            "degraded_cer_with_preprocessing": degraded_with,
            "degraded_cer_without_preprocessing": degraded_without,
            "preprocessing_improvement": (
                round(degraded_without - degraded_with, 4)
                if degraded_with is not None and degraded_without is not None
                else None
            ),
            "items": rows,
        }
    if not samples:
        reason = "; ".join(unavailable) or providers.ocr.reason or "OCR weights/runtime missing"
        return _stage_row("ocr", providers.ocr.name, None, reason), {
            "status": "NOT RUN", "reason": reason, "languages": language_results
        }
    return _stage_row("ocr", "paddleocr", samples), {
        "status": "RUN",
        "provider": "paddleocr",
        "model_versions": sorted(set(versions)),
        "threshold": threshold,
        "preprocessing": "production EXIF orientation + aspect-preserving resize from preprocessing.py",
        "languages": language_results,
    }


def _rank(query: list[float], gallery: list[tuple[str, str, list[float]]], *, exclude: set[str] | None = None) -> list[str]:
    excluded = exclude or set()
    scored = []
    for item_id, _group, vector in gallery:
        if item_id not in excluded:
            scored.append((sum(a * b for a, b in zip(query, vector)), item_id))
    scored.sort(key=lambda row: (-row[0], row[1]))
    return [item_id for _score, item_id in scored]


def _retrieval_summary(rankings: list[list[str]], relevant: list[set[str]]) -> dict:
    return {
        "queries": len(rankings),
        "recall_at_1": round(recall_at_k(rankings, relevant, 1), 4),
        "recall_at_5": round(recall_at_k(rankings, relevant, 5), 4),
        "mrr": round(mean_reciprocal_rank(rankings, relevant), 4),
    }


def run_embedding(stage, root: Path, items: list[dict]) -> tuple[dict, dict]:
    if not stage.available:
        reason = stage.reason or "embedding weights/runtime missing"
        return _stage_row("embedding", stage.name, None, reason), {"status": "NOT RUN", "reason": reason}
    embedder = stage.provider
    samples: list[float] = []
    gallery: list[tuple[str, str, list[float]]] = []
    warm_image = _production_decode(root / items[0]["file"])
    warm_started = time.perf_counter()
    embedder.embed_rgb(warm_image.rgb, warm_image.width, warm_image.height)
    cold_start_ms = round((time.perf_counter() - warm_started) * 1000.0, 2)
    for item in items:
        image = _production_decode(root / item["file"])
        started = time.perf_counter()
        vector = embedder.embed_rgb(image.rgb, image.width, image.height)
        samples.append((time.perf_counter() - started) * 1000.0)
        gallery.append((item["id"], item["group"], vector))

    by_group: dict[str, set[str]] = defaultdict(set)
    for item_id, group, _vector in gallery:
        by_group[group].add(item_id)
    text_rankings, text_relevant = [], []
    for group in sorted(by_group):
        query_text = next(item["text_query"] for item in items if item["group"] == group)
        text_rankings.append(_rank(embedder.embed_text(query_text), gallery))
        text_relevant.append(by_group[group])

    image_rankings, image_relevant = [], []
    for item in items:
        if item["degradation"] != "clean":
            continue
        vector = next(vector for item_id, _group, vector in gallery if item_id == item["id"])
        image_rankings.append(_rank(vector, gallery, exclude={item["id"]}))
        image_relevant.append(by_group[item["group"]] - {item["id"]})
    return _stage_row("embedding", stage.name, samples), {
        "status": "RUN",
        "provider": stage.name,
        "model_version": stage.model_version,
        "gallery_size": len(gallery),
        "cold_start_ms": cold_start_ms,
        "text_to_image": _retrieval_summary(text_rankings, text_relevant),
        "image_to_image": _retrieval_summary(image_rankings, image_relevant),
    }


def run_real_vision(providers, dataset: Path, stages: set[str]) -> dict:
    root, items = load_real_dataset(dataset)
    speed = []
    result: dict[str, Any] = {"dataset": {"path": "backend/benchmarks/fixtures/real", "images": len(items)}}
    runners = {
        "detection": lambda: run_detection(providers.detector, providers.settings, root, items),
        "ocr": lambda: run_ocr(providers, root, items),
        "embedding": lambda: run_embedding(providers.embedding, root, items),
    }
    for stage in ("detection", "ocr", "embedding"):
        if stage not in stages:
            row = _stage_row(stage, "not selected", None, "stage not selected")
            metric = {"status": "NOT RUN", "reason": "stage not selected"}
        else:
            row, metric = runners[stage]()
        speed.append(row)
        result[stage] = metric
    result["speed"] = speed
    return result


def render_real_vision_markdown(result: dict) -> str:
    meta, machine = result["meta"], result["machine"]
    lines = [
        f"# Real vision baseline — {meta['date']}",
        "",
        "> **CPU, not tuned.** Real providers and real model weights were used. Missing stages are explicitly marked NOT RUN; no result is fabricated.",
        "",
        f"Command: `{meta['command']}`  ",
        f"Raw JSON: `{meta['json_name']}`",
        "",
        "## Hardware and run",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Timestamp (UTC) | {meta['timestamp_utc']} |",
        f"| Git commit | `{meta.get('git_commit') or 'unknown'}` |",
        f"| Dataset images | {result['dataset']['images']} |",
        f"| OS | {machine['os']} |",
        f"| CPU | {machine['cpu']} |",
        f"| Logical CPUs | {machine['logical_cpus']} |",
        f"| RAM | {machine['total_ram_gb']} GB |",
        f"| Python | {machine['python']} ({machine['architecture']}) |",
        f"| Peak RSS (whole run) | {meta.get('peak_rss_mb')} MB |",
        "",
        "## Models",
        "",
        "| Stage | Provider | Model / version | Status |",
        "|---|---|---|---|",
    ]
    for model in result["models"]:
        note = model.get("reason") or model.get("note") or ""
        version = model.get("model_version") or note or "—"
        lines.append(f"| {model['stage']} | {model['provider']} | {version} | {model['status']} |")
    lines += ["", "### Local model assets", "", "| Asset | File | Upstream revision | SHA-256 | Bytes |", "|---|---|---|---|---:|"]
    for asset in result.get("model_assets", []):
        lines.append(f"| {asset['name']} | {asset['file']} | {asset['revision']} | `{asset['sha256']}` | {asset['bytes']} |")
    lines += [
        "",
        "## Speed",
        "",
        "Stage inference only; preprocessing decode and provider construction/warm-up are excluded. Peak RSS is the cumulative process high-water mark after each stage.",
        "",
        "| Stage | Provider | Status | n | p50 ms | p95 ms | max ms | Peak RSS MB |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in result["speed"]:
        if row["status"] == "RUN":
            lines.append(f"| {row['stage']} | {row['provider']} | RUN | {row['n']} | {row['p50_ms']} | {row['p95_ms']} | {row['max_ms']} | {row['peak_rss_mb_after']} |")
        else:
            lines.append(f"| {row['stage']} | {row['provider']} | NOT RUN: {row['reason']} | — | — | — | — | {row['peak_rss_mb_after']} |")

    detection = result["detection"]
    lines += ["", "## Detection quality", ""]
    if detection["status"] != "RUN":
        lines.append(f"**NOT RUN: {detection['reason']}**")
    else:
        lines += [f"Configured confidence threshold: **{detection['threshold']}**.", "", "| Label | TP | FP | FN | Precision | Recall |", "|---|---:|---:|---:|---:|---:|"]
        for label, metric in detection["per_label"].items():
            precision = "—" if metric["precision"] is None else f"{metric['precision']:.3f}"
            recall = "—" if metric["recall"] is None else f"{metric['recall']:.3f}"
            lines.append(f"| {label} | {metric['tp']} | {metric['fp']} | {metric['fn']} | {precision} | {recall} |")

    ocr = result["ocr"]
    lines += ["", "## OCR quality", ""]
    if ocr["status"] != "RUN":
        lines.append(f"**NOT RUN: {ocr['reason']}**")
    else:
        lines += [
            "CER is character error rate (lower is better). The preprocessing comparison isolates the production EXIF-orientation and resize plan; it is not a claim of contrast or deblurring enhancement.",
            "",
            "| Language | Status | CER | Degraded CER with | Degraded CER without | Improvement |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for language in ("en", "ar"):
            row = ocr["languages"][language]
            if row["status"] != "RUN":
                lines.append(f"| {language} | NOT RUN: {row['reason']} | — | — | — | — |")
            else:
                lines.append(f"| {language} | RUN | {row['cer']:.4f} | {row['degraded_cer_with_preprocessing']:.4f} | {row['degraded_cer_without_preprocessing']:.4f} | {row['preprocessing_improvement']:.4f} |")

    embedding = result["embedding"]
    lines += ["", "## Embedding search quality", ""]
    if embedding["status"] != "RUN":
        lines.append(f"**NOT RUN: {embedding['reason']}**")
    else:
        lines += [f"OpenCLIP cold start / first load: **{embedding['cold_start_ms']:.2f} ms** (excluded from steady-state speed).", "", "| Direction | Queries | Recall@1 | Recall@5 | MRR |", "|---|---:|---:|---:|---:|"]
        for key, label in (("text_to_image", "text → image"), ("image_to_image", "image → image")):
            row = embedding[key]
            lines.append(f"| {label} | {row['queries']} | {row['recall_at_1']:.4f} | {row['recall_at_5']:.4f} | {row['mrr']:.4f} |")

    lines += ["", "## Caveats", ""]
    lines.extend(f"- {item}" for item in result["caveats"])
    lines.append("")
    return "\n".join(lines)
