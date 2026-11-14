"""Vision runtime tests: REAL Pillow decoding and REAL numpy YOLO post-processing.

What is real here: image decoding, EXIF orientation, resizing, quality
metrics, letterboxing, YOLO output decoding, NMS, OCR reading order and
PaddleOCR output parsing all run on actual pixels / tensors.

What is NOT verified here: a trained detector or OCR model. Detector/OCR
objects below are fakes or synthetic tensors. The opt-in real-model test is in
tests/integration/test_vision_models_real.py.
"""

from __future__ import annotations

import io
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

np = pytest.importorskip("numpy")
PIL = pytest.importorskip("PIL")
from PIL import Image, ImageOps  # noqa: E402

from app.schemas.evidence import BoundingBox, OcrLine  # noqa: E402
from app.schemas.sessions import ConsentRecord  # noqa: E402
from app.services.vision.adapters import parse_paddle_output  # noqa: E402
from app.services.vision.decoder import PillowDecoder, frame_quality  # noqa: E402
from app.services.vision.image_validation import ImageValidationError, validate_image  # noqa: E402
from app.services.vision.onnx_yolo import (  # noqa: E402
    OnnxYoloDetector,
    decode_output,
    letterbox,
    nms,
    normalize_label,
    parse_names_metadata,
    unletterbox,
)
from app.services.vision.pipeline import (  # noqa: E402
    InferenceExecutor,
    ProcessingCancelled,
    VisionPipeline,
)
from app.services.vision.preprocessing import DecodedImage, plan_preprocessing  # noqa: E402
from app.services.vision.providers import (  # noqa: E402
    ProviderUnavailable,
    RawDetection,
    is_rtl_text,
    reading_order,
)

NOW = datetime(2026, 11, 10, 1, 0, tzinfo=timezone.utc)


def consent(**overrides) -> ConsentRecord:
    data = dict(policy_version="v1", camera=True, recorded_at=NOW)
    data.update(overrides)
    return ConsentRecord(**data)


def quadrant_image(w: int = 64, h: int = 32) -> Image.Image:
    """Four solid quadrants so orientation errors are visible and survive JPEG."""
    img = Image.new("RGB", (w, h))
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]
    for i, c in enumerate(colors):
        x0, y0 = (i % 2) * w // 2, (i // 2) * h // 2
        img.paste(c, (x0, y0, x0 + w // 2, y0 + h // 2))
    return img


def encode(img: Image.Image, fmt: str = "PNG", orientation: int | None = None, **kw) -> bytes:
    buf = io.BytesIO()
    if orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = orientation
        kw["exif"] = exif.tobytes()
    img.save(buf, format=fmt, **kw)
    return buf.getvalue()


def decode(data: bytes, max_side: int = 1280) -> DecodedImage:
    image = validate_image(data)
    plan = plan_preprocessing(image, max_side=max_side)
    return PillowDecoder().decode(data, plan)


# ----- decoder --------------------------------------------------------------------------


def test_png_decodes_to_exact_rgb_pixels() -> None:
    img = quadrant_image()
    out = decode(encode(img))
    assert (out.width, out.height) == (64, 32)
    assert out.rgb == img.tobytes()


@pytest.mark.parametrize("orientation", range(1, 9))
def test_exif_orientation_matches_pillow_reference(orientation: int) -> None:
    data = encode(quadrant_image(), "JPEG", orientation=orientation, quality=95)
    assert validate_image(data).exif_orientation == orientation
    out = decode(data)
    reference = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    assert (out.width, out.height) == reference.size
    assert out.rgb == reference.tobytes()


def test_large_image_is_resized_preserving_aspect() -> None:
    out = decode(encode(Image.new("RGB", (2000, 1000), (10, 20, 30))), max_side=640)
    assert (out.width, out.height) == (640, 320)


def test_rgba_and_greyscale_are_converted_to_rgb() -> None:
    rgba = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
    assert decode(encode(rgba)).rgb[:3] == b"\xff\xff\xff"  # transparent -> white
    grey = Image.new("L", (20, 20), 128)
    assert decode(encode(grey)).rgb[:3] == b"\x80\x80\x80"


def test_webp_decodes() -> None:
    out = decode(encode(quadrant_image(), "WEBP", lossless=True))
    assert (out.width, out.height) == (64, 32)


def test_corrupt_pixel_stream_is_rejected_without_content() -> None:
    import struct
    import zlib

    # Valid PNG signature, IHDR (with CRC) and IEND, but an IDAT that is not zlib data.
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", b"\x00not-a-zlib-stream" * 4)
        + chunk(b"IEND", b"")
    )
    with pytest.raises(ImageValidationError) as exc:
        decode(data)
    assert exc.value.reason == "corrupt"
    assert "not-a-zlib" not in str(exc.value)


def test_header_size_mismatch_is_rejected() -> None:
    data = encode(quadrant_image())
    image = validate_image(data)
    plan = plan_preprocessing(image)
    wrong = type(plan)(**{**plan.__dict__, "source_size": (99, 99)})
    with pytest.raises(ImageValidationError):
        PillowDecoder().decode(data, wrong)


def test_bomb_guard_uses_configured_pixel_bound() -> None:
    data = encode(Image.new("RGB", (400, 400)))
    plan = plan_preprocessing(validate_image(data))
    with pytest.raises(ImageValidationError) as exc:
        PillowDecoder(max_pixels=1000).decode(data, plan)
    assert exc.value.reason == "too_many_pixels"
    assert Image.MAX_IMAGE_PIXELS != 1000  # process-global restored


# ----- quality --------------------------------------------------------------------------


def _decoded(img: Image.Image) -> DecodedImage:
    rgb = img.convert("RGB")
    return DecodedImage(rgb.width, rgb.height, rgb.tobytes())


def test_dark_frame_is_flagged() -> None:
    q = frame_quality(_decoded(Image.new("RGB", (64, 64), (5, 5, 5))))
    assert q.too_dark and "image_too_dark" in q.issues


def test_overexposed_frame_is_flagged() -> None:
    q = frame_quality(_decoded(Image.new("RGB", (64, 64), (255, 255, 255))))
    assert q.overexposed and "image_overexposed" in q.issues


def test_flat_frame_is_blurry_and_checkerboard_is_sharp() -> None:
    flat = frame_quality(_decoded(Image.new("RGB", (64, 64), (128, 128, 128))))
    board = np.indices((64, 64)).sum(axis=0) % 2 * 255
    sharp = frame_quality(_decoded(Image.fromarray(board.astype("uint8"))))
    assert flat.blurry and not sharp.blurry
    assert sharp.score > flat.score


# ----- YOLO post-processing -------------------------------------------------------------


def test_letterbox_and_unletterbox_round_trip() -> None:
    img = DecodedImage(200, 100, b"\x00" * 200 * 100 * 3)
    tensor, lb = letterbox(img, (640, 640))
    assert tensor.shape == (1, 3, 640, 640) and tensor.dtype == np.float32
    assert lb.scale == pytest.approx(3.2) and lb.pad_y == 160 and lb.pad_x == 0
    # Padding is grey 114, image region is black.
    assert tensor[0, 0, 0, 0] == pytest.approx(114 / 255)
    assert tensor[0, 0, 320, 320] == 0.0
    boxes = unletterbox(np.array([[288.0, 288.0, 352.0, 352.0]]), lb)
    assert boxes[0].tolist() == pytest.approx([90.0, 40.0, 110.0, 60.0])


def test_nms_suppresses_overlaps_only() -> None:
    boxes = np.array([[0, 0, 10, 10], [1, 1, 10, 10], [50, 50, 60, 60]], dtype=np.float32)
    scores = np.array([0.9, 0.8, 0.7], dtype=np.float32)
    assert nms(boxes, scores, 0.5).tolist() == [0, 2]


def test_decode_yolov8_layout_is_class_aware() -> None:
    nc, n = 3, 6
    out = np.zeros((1, 4 + nc, n), dtype=np.float32)

    def put(i, cx, cy, w, h, cls, score):
        out[0, :4, i] = (cx, cy, w, h)
        out[0, 4 + cls, i] = score

    put(0, 100, 100, 40, 40, 0, 0.9)
    put(1, 102, 101, 40, 40, 0, 0.8)  # duplicate of 0: suppressed
    put(2, 101, 100, 40, 40, 1, 0.85)  # same place, other class: kept
    put(3, 300, 300, 20, 20, 2, 0.1)  # below threshold
    boxes, scores, classes = decode_output(
        out, num_classes=nc, score_threshold=0.25, iou_threshold=0.45, max_detections=10
    )
    assert classes.tolist() == [0, 1]
    assert scores.tolist() == pytest.approx([0.9, 0.85])
    assert boxes[0].tolist() == pytest.approx([80, 80, 120, 120])


def test_decode_end_to_end_layout() -> None:
    out = np.array([[[10, 10, 50, 50, 0.9, 1], [0, 0, 5, 5, 0.1, 0], [1, 1, 9, 9, 0.8, 7]]], dtype=np.float32)
    boxes, scores, classes = decode_output(
        out, num_classes=3, score_threshold=0.25, iou_threshold=0.45, max_detections=10
    )
    assert classes.tolist() == [1]  # class 7 is outside the label set: dropped


def test_decode_rejects_non_finite_and_mismatched_output() -> None:
    bad = np.full((1, 7, 4), np.nan, dtype=np.float32)
    with pytest.raises(ValueError):
        decode_output(bad, num_classes=3, score_threshold=0.2, iou_threshold=0.5, max_detections=5)
    with pytest.raises(ValueError):
        decode_output(np.zeros((1, 9, 4)), num_classes=3, score_threshold=0.2, iou_threshold=0.5, max_detections=5)


def test_names_metadata_is_parsed_safely() -> None:
    assert parse_names_metadata("{0: 'person', 1: 'traffic_light'}") == {0: "person", 1: "traffic light"}
    with pytest.raises(ProviderUnavailable):
        parse_names_metadata("__import__('os').system('x')")
    with pytest.raises(ProviderUnavailable):
        parse_names_metadata("{0: 'a', 2: 'b'}")
    assert normalize_label("  Stop_Sign ") == "stop sign"


def test_onnx_detector_refuses_missing_or_relative_paths(tmp_path) -> None:
    with pytest.raises(ProviderUnavailable):
        OnnxYoloDetector("yolo11n.onnx")
    with pytest.raises(ProviderUnavailable):
        OnnxYoloDetector(tmp_path / "missing.onnx")
    pt = tmp_path / "model.pt"
    pt.write_bytes(b"x")
    with pytest.raises(ProviderUnavailable):
        OnnxYoloDetector(pt)


# ----- OCR reading order and parsing ----------------------------------------------------


def _line(text: str, x0: float, y0: float, x1: float, y1: float) -> OcrLine:
    return OcrLine(text=text, confidence=0.9, bbox=BoundingBox(x_min=x0, y_min=y0, x_max=x1, y_max=y1))


def test_reading_order_groups_rows_ltr() -> None:
    lines = [
        _line("World", 0.5, 0.11, 0.8, 0.2),
        _line("Hello", 0.1, 0.10, 0.4, 0.2),
        _line("Second row", 0.1, 0.4, 0.6, 0.5),
    ]
    assert [ln.text for ln in reading_order(lines)] == ["Hello", "World", "Second row"]


def test_reading_order_rtl_rows_read_right_to_left() -> None:
    lines = [_line("مخرج", 0.1, 0.1, 0.4, 0.2), _line("الطوارئ", 0.5, 0.1, 0.9, 0.2)]
    # Arabic is read from the right: the right-hand fragment comes first.
    assert [ln.text for ln in reading_order(lines)] == ["الطوارئ", "مخرج"]
    assert is_rtl_text("مخرج الطوارئ") and not is_rtl_text("EXIT 3")


def test_parse_paddle_v2_output() -> None:
    out = [[[[[1, 2], [30, 2], [30, 12], [1, 12]], ("EXIT", 0.97)], ["garbage"]]]
    lines = parse_paddle_output(out, language="en")
    assert len(lines) == 1 and lines[0].text == "EXIT" and lines[0].box == (1, 2, 30, 12)


def test_parse_paddle_v3_output() -> None:
    polys = [np.array([[5, 5], [50, 5], [50, 20], [5, 20]])]
    out = [{"res": {"rec_texts": ["OPEN"], "rec_scores": [0.88], "rec_polys": polys}}]
    lines = parse_paddle_output(out, language="en")
    assert lines[0].text == "OPEN" and lines[0].box == (5, 5, 50, 20) and lines[0].language == "en"
    assert parse_paddle_output([None, {"rec_texts": []}], language="en") == []


# ----- pipeline: real decoder, timeouts, cancellation -----------------------------------


class SlowDetector:
    name, model_version, labels = "slow", "t", frozenset({"door"})

    def detect(self, image):
        time.sleep(0.5)
        return [RawDetection("door", 0.9, (0, 0, 10, 10))]


class QuickDetector:
    name, model_version, labels = "quick", "t", frozenset({"door"})

    def detect(self, image):
        assert image.width == 64 and len(image.rgb) == 64 * 32 * 3  # real pixels arrived
        return [RawDetection("door", 0.9, (0, 0, 32, 16))]


def _process(pipeline: VisionPipeline, **kw):
    return pipeline.process_frame(
        session_id=uuid4(),
        consent=consent(),
        session_active=True,
        captured_at=NOW - timedelta(seconds=1),
        image_bytes=encode(quadrant_image()),
        **kw,
    )


def test_pipeline_with_real_decoder_records_quality_and_latency() -> None:
    pipeline = VisionPipeline(
        detector=QuickDetector(), decoder=PillowDecoder(), clock=lambda: NOW, quality_fn=frame_quality
    )
    result = _process(pipeline)
    ev = result.evidence
    assert ev.detections[0].label == "door"
    assert ev.quality_score is not None and 0 <= ev.quality_score <= 1
    assert ev.provenance.decoder.startswith("pillow-")
    assert ev.provenance.detection.latency_ms is not None
    assert ev.storage_ref is None


def test_step_timeout_is_recorded_as_failed() -> None:
    executor = InferenceExecutor(max_workers=1)
    try:
        pipeline = VisionPipeline(
            detector=SlowDetector(),
            decoder=PillowDecoder(),
            clock=lambda: NOW,
            executor=executor,
            step_timeout_seconds=0.05,
        )
        result = _process(pipeline)
    finally:
        executor.shutdown()
    assert result.evidence is None  # nothing ran successfully: no evidence invented
    assert "detector_timeout" in result.issues


def test_cancellation_between_stages() -> None:
    pipeline = VisionPipeline(detector=QuickDetector(), decoder=PillowDecoder(), clock=lambda: NOW)
    with pytest.raises(ProcessingCancelled):
        _process(pipeline, should_continue=lambda: False)
