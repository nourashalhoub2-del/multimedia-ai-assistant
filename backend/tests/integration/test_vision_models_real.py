"""Opt-in REAL model smoke tests (object detection / OCR).

SKIPPED BY DEFAULT. Nothing here has run yet in this repository: no model files
are installed (docs/vision-model-setup.md). Until these pass, object detection
and OCR must not be described as working.

Enable (absolute local paths; nothing is downloaded):
    VIEWSENSE_REAL_YOLO_ONNX=C:\\models\\yolo11n.onnx         # needs onnxruntime
    VIEWSENSE_REAL_OCR_DET_DIR=C:\\models\\PP-OCRv5_mobile_det # needs paddleocr
    VIEWSENSE_REAL_OCR_REC_DIR=C:\\models\\en_PP-OCRv5_mobile_rec
Optional real-scene fixture (non-private, consented image, NOT committed):
    VIEWSENSE_REAL_SCENE_IMAGE=C:\\fixtures\\street_scene.jpg
    VIEWSENSE_REAL_SCENE_EXPECT_LABEL=person

The synthetic checks prove the adapter loads, runs on CPU and returns output that
passes the evidence contract. Only the real-scene check says anything about
recognition quality, and only for that one image.
"""

from __future__ import annotations

import io
import os
import time
from pathlib import Path

import pytest

pytest.importorskip("PIL")
pytest.importorskip("numpy")
from PIL import Image, ImageDraw  # noqa: E402

from app.services.vision.decoder import PillowDecoder  # noqa: E402
from app.services.vision.image_validation import ImageLimits, validate_image  # noqa: E402
from app.services.vision.preprocessing import plan_preprocessing  # noqa: E402
from app.services.vision.providers import OcrConfig, normalize_detections, normalize_ocr  # noqa: E402

YOLO = os.environ.get("VIEWSENSE_REAL_YOLO_ONNX", "")
OCR_DET = os.environ.get("VIEWSENSE_REAL_OCR_DET_DIR", "")
OCR_REC = os.environ.get("VIEWSENSE_REAL_OCR_REC_DIR", "")
SCENE = os.environ.get("VIEWSENSE_REAL_SCENE_IMAGE", "")


def _decode(data: bytes):
    image = validate_image(data, limits=ImageLimits(max_bytes=16 * 1024 * 1024))
    return PillowDecoder().decode(data, plan_preprocessing(image, max_side=1280))


def _sign(text: str = "EXIT") -> bytes:
    img = Image.new("RGB", (640, 320), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 120), text, fill=(0, 0, 0), font_size=120)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.skipif(not YOLO, reason="VIEWSENSE_REAL_YOLO_ONNX not set (no local model)")
def test_real_yolo_onnx_runs_and_respects_contract() -> None:
    pytest.importorskip("onnxruntime")
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    detector = OnnxYoloDetector(YOLO)
    image = _decode(_sign())
    started = time.perf_counter()
    raw = detector.detect(image)
    latency = time.perf_counter() - started
    detections = normalize_detections(raw, allowed_labels=detector.labels, width=image.width, height=image.height)
    assert all(d.label in detector.labels for d in detections)
    print(f"yolo-onnx: {len(detections)} detections, {latency * 1000:.0f} ms on CPU")


@pytest.mark.skipif(not (YOLO and SCENE), reason="real scene fixture not configured")
def test_real_yolo_onnx_on_scene_fixture() -> None:
    pytest.importorskip("onnxruntime")
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    detector = OnnxYoloDetector(YOLO)
    image = _decode(Path(SCENE).read_bytes())
    detections = normalize_detections(
        detector.detect(image), allowed_labels=detector.labels, width=image.width, height=image.height
    )
    expected = os.environ.get("VIEWSENSE_REAL_SCENE_EXPECT_LABEL")
    if expected:
        assert expected in {d.label for d in detections}


@pytest.mark.skipif(not (OCR_DET and OCR_REC), reason="PaddleOCR model dirs not set")
def test_real_paddleocr_reads_a_rendered_sign() -> None:
    pytest.importorskip("paddleocr")
    from app.services.vision.adapters import PaddleOcrEngine

    engine = PaddleOcrEngine(language="en", det_model_dir=OCR_DET, rec_model_dir=OCR_REC)
    image = _decode(_sign("EXIT"))
    lines = normalize_ocr(engine.read(image, frozenset({"en"})), width=image.width, height=image.height,
                          config=OcrConfig())
    assert any("EXIT" in line.text.upper() for line in lines)
    blank = _decode(_sign(""))
    assert normalize_ocr(engine.read(blank, frozenset({"en"})), width=blank.width, height=blank.height) == []
