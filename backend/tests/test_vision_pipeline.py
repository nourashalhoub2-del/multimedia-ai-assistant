"""Vision foundation tests: real header parsing, output validation, pipeline rules.

Fixtures are generated in-process (valid PNGs via zlib; structurally valid
JPEG/WebP headers). No camera images, no model weights, no network.
Detector/OCR here are FAKES: these tests prove contracts and validation,
NOT real model quality.
"""

from __future__ import annotations

import math
import struct
import zlib
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.schemas.evidence import FrameEvidence
from app.schemas.sessions import ConsentRecord
from app.schemas.vlm import EvidenceFrame
from app.services.vision.adapters import PaddleOcrEngine, YoloDetector
from app.services.vision.image_validation import (
    ImageLimits,
    ImageValidationError,
    sniff_format,
    validate_capture_time,
    validate_image,
)
from app.services.vision.pipeline import ConsentRequired, VisionPipeline
from app.services.vision.preprocessing import DecodedImage, plan_preprocessing
from app.services.vision.providers import (
    DetectionConfig,
    InvalidProviderOutput,
    OcrConfig,
    ProviderUnavailable,
    RawDetection,
    RawOcrLine,
    UnsupportedOcrLanguage,
    normalize_box,
    normalize_detections,
    normalize_ocr,
    normalize_text,
)

NOW = datetime(2026, 11, 10, 1, 0, tzinfo=timezone.utc)


# ----- fixtures --------------------------------------------------------------------


def png(width: int, height: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + b"\x80\x80\x80" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def jpeg(width: int, height: int, orientation: int | None = None) -> bytes:
    out = b"\xff\xd8"
    if orientation is not None:
        tiff = b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 1)
        tiff += struct.pack("<HHIHH", 0x0112, 3, 1, orientation, 0) + struct.pack("<I", 0)
        app1 = b"Exif\x00\x00" + tiff
        out += b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1
    sof = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x11\x00\x02\x11\x00\x03\x11\x00"
    out += b"\xff\xc0" + struct.pack(">H", len(sof) + 2) + sof
    sos = b"\x03\x01\x00\x02\x11\x03\x11\x00\x3f\x00"
    out += b"\xff\xda" + struct.pack(">H", len(sos) + 2) + sos + b"\x12\x34\x56" + b"\xff\xd9"
    return out


def webp_vp8x(width: int, height: int) -> bytes:
    body = b"\x00\x00\x00\x00" + (width - 1).to_bytes(3, "little") + (height - 1).to_bytes(3, "little")
    chunk = b"VP8X" + struct.pack("<I", len(body)) + body
    payload = b"WEBP" + chunk + b"\x00" * 8
    return b"RIFF" + struct.pack("<I", len(payload)) + payload


def consent(**overrides) -> ConsentRecord:
    base = dict(policy_version="t", camera=True, microphone=False, live_stream=False, recorded_at=NOW)
    base.update(overrides)
    return ConsentRecord(**base)


# ----- validation ------------------------------------------------------------------


def test_valid_png_jpeg_webp_are_parsed_without_decoding() -> None:
    p = validate_image(png(64, 48))
    assert (p.format, p.width, p.height, p.mime_type) == ("png", 64, 48, "image/png")
    j = validate_image(jpeg(640, 480))
    assert (j.format, j.width, j.height, j.exif_orientation) == ("jpeg", 640, 480, 1)
    w = validate_image(webp_vp8x(320, 200))
    assert (w.format, w.width, w.height) == ("webp", 320, 200)


def test_exif_orientation_swaps_display_size() -> None:
    image = validate_image(jpeg(640, 480, orientation=6))
    assert image.exif_orientation == 6 and image.display_size == (480, 640)


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "empty"),
        (b"GIF89a" + b"\x00" * 40, "unsupported_format"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "unsupported_format"),
        (png(32, 32)[:-12], "corrupt"),  # IEND missing (truncated)
        (jpeg(32, 32)[:-2], "corrupt"),  # EOI missing
    ],
)
def test_rejects_empty_unsupported_and_corrupt(data: bytes, reason: str) -> None:
    with pytest.raises(ImageValidationError) as exc:
        validate_image(data)
    assert exc.value.reason == reason


def test_png_header_crc_tampering_is_corrupt() -> None:
    data = bytearray(png(32, 32))
    data[18] ^= 0xFF  # width byte inside IHDR without fixing the CRC
    with pytest.raises(ImageValidationError) as exc:
        validate_image(bytes(data))
    assert exc.value.reason == "corrupt"


def test_size_and_pixel_bounds_including_decompression_bomb() -> None:
    with pytest.raises(ImageValidationError) as exc:
        validate_image(png(64, 64), limits=ImageLimits(max_bytes=50))
    assert exc.value.reason == "too_large"
    # A tiny file declaring a huge canvas is refused before any decoder sees it.
    with pytest.raises(ImageValidationError) as exc:
        validate_image(jpeg(4000, 4000))
    assert exc.value.reason == "too_many_pixels"
    with pytest.raises(ImageValidationError) as exc:
        validate_image(jpeg(5000, 100))
    assert exc.value.reason == "dimensions_too_large"
    with pytest.raises(ImageValidationError) as exc:
        validate_image(png(8, 8))
    assert exc.value.reason == "dimensions_too_small"


def test_declared_mime_must_match_sniffed_format() -> None:
    validate_image(jpeg(64, 64), declared_mime="image/jpg")
    with pytest.raises(ImageValidationError) as exc:
        validate_image(png(64, 64), declared_mime="image/jpeg")
    assert exc.value.reason == "mime_mismatch"


def test_capture_time_rules() -> None:
    validate_capture_time(NOW - timedelta(seconds=10), now=NOW)
    for when, reason in [
        (datetime(2026, 11, 10, 1, 0), "timestamp_naive"),
        (NOW + timedelta(minutes=1), "timestamp_in_future"),
        (NOW - timedelta(hours=1), "timestamp_too_old"),
    ]:
        with pytest.raises(ImageValidationError) as exc:
            validate_capture_time(when, now=NOW)
        assert exc.value.reason == reason


def test_sniff_never_trusts_extension_like_content() -> None:
    assert sniff_format(b"\xff\xd8\xff") == "jpeg"
    assert sniff_format(b"RIFF\x00\x00\x00\x00AVI ") is None


# ----- preprocessing plan -----------------------------------------------------------


def test_plan_uprights_then_downscales_preserving_aspect() -> None:
    plan = plan_preprocessing(validate_image(jpeg(4000, 3000, orientation=6)), max_side=1280)
    assert plan.rotate_degrees == 90 and plan.upright_size == (3000, 4000)
    assert plan.target_size == (960, 1280)
    assert math.isclose(plan.target_size[0] / plan.target_size[1], 3000 / 4000, rel_tol=0.01)


def test_plan_never_upscales_and_is_deterministic() -> None:
    image = validate_image(png(320, 240))
    first, second = plan_preprocessing(image), plan_preprocessing(image)
    assert first == second and first.target_size == (320, 240) and first.is_identity


# ----- provider output validation --------------------------------------------------

LABELS = frozenset({"door", "person", "chair"})


def test_pixel_boxes_are_normalised_and_low_confidence_dropped() -> None:
    result = normalize_detections(
        [
            RawDetection("Door", 0.9, (10, 20, 110, 220)),
            RawDetection("chair", 0.2, (0, 0, 10, 10)),
        ],
        allowed_labels=LABELS,
        width=200,
        height=400,
        config=DetectionConfig(min_confidence=0.35),
    )
    assert [d.label for d in result] == ["door"]
    assert (result[0].bbox.x_min, result[0].bbox.y_max) == (0.05, 0.55)


def test_empty_scene_returns_empty_list_honestly() -> None:
    assert normalize_detections([], allowed_labels=LABELS, width=10, height=10) == []


@pytest.mark.parametrize(
    "raw",
    [
        RawDetection("elephant", 0.9, (0, 0, 5, 5)),  # invented label
        RawDetection("door", float("nan"), (0, 0, 5, 5)),
        RawDetection("door", 1.5, (0, 0, 5, 5)),
        RawDetection("door", 0.9, (5, 5, 1, 1)),  # inverted
        RawDetection("door", 0.9, (0, 0, 50, 5)),  # far outside a 10x10 image
        RawDetection("door", 0.9, (0, 0, float("inf"), 5)),
    ],
)
def test_invalid_model_output_is_rejected_not_repaired(raw: RawDetection) -> None:
    with pytest.raises(InvalidProviderOutput):
        normalize_detections([raw], allowed_labels=LABELS, width=10, height=10)


def test_small_overshoot_is_clamped() -> None:
    box = normalize_box((-0.01, 0.0, 1.01, 0.5), normalized=True, width=1, height=1)
    assert (box.x_min, box.x_max) == (0.0, 1.0)


def test_detection_count_is_bounded_and_ordered() -> None:
    raw = [RawDetection("person", 0.5 + i / 100, (0, 0, 1, 1), normalized=True) for i in range(10)]
    result = normalize_detections(
        raw, allowed_labels=LABELS, width=1, height=1, config=DetectionConfig(max_detections=3)
    )
    assert [round(d.confidence, 2) for d in result] == [0.59, 0.58, 0.57]


def test_ocr_text_is_cleaned_and_unreadable_text_dropped() -> None:
    lines = normalize_ocr(
        [
            RawOcrLine("  EXIT\u0000\n", 0.95, (0, 0, 0.5, 0.2), normalized=True, language="en"),
            RawOcrLine("   ", 0.99, (0, 0.3, 0.5, 0.4), normalized=True),
            RawOcrLine("blurry", 0.2, (0, 0.5, 0.5, 0.6), normalized=True),
        ],
        width=1,
        height=1,
    )
    assert [line.text for line in lines] == ["EXIT"]


def test_arabic_text_is_preserved_including_joiners() -> None:
    text = normalize_text("مخرج‌ الطوارئ", max_chars=50)
    assert text == "مخرج‌ الطوارئ"


def test_ocr_unsupported_language_is_explicit() -> None:
    with pytest.raises(UnsupportedOcrLanguage):
        OcrConfig(languages=frozenset({"fr"}))
    with pytest.raises(UnsupportedOcrLanguage):
        normalize_ocr(
            [RawOcrLine("Sortie", 0.9, (0, 0, 1, 1), normalized=True, language="fr")],
            width=1,
            height=1,
        )


# ----- pipeline ---------------------------------------------------------------------


class FakeDecoder:
    name = "fake"

    def decode(self, data, plan) -> DecodedImage:
        w, h = plan.target_size
        return DecodedImage(w, h, b"\x00" * (w * h * 3))


class FakeDetector:
    name, model_version, labels = "fake-detector", "t1", LABELS

    def __init__(self, raw=None, error: Exception | None = None) -> None:
        self.raw, self.error = raw or [], error

    def detect(self, image):
        if self.error:
            raise self.error
        return self.raw


class FakeOcr:
    name, model_version = "fake-ocr", "t1"

    def __init__(self, raw=None, languages=frozenset({"en"}), error: Exception | None = None) -> None:
        self.raw, self.languages, self.error = raw or [], languages, error
        self.calls = 0

    def read(self, image, languages):
        self.calls += 1
        if self.error:
            raise self.error
        return self.raw


def _pipeline(**kwargs) -> VisionPipeline:
    kwargs.setdefault("decoder", FakeDecoder())
    return VisionPipeline(clock=lambda: NOW, **kwargs)


def _run(pipeline: VisionPipeline, **overrides):
    args = dict(
        session_id=uuid4(),
        consent=consent(),
        session_active=True,
        captured_at=NOW - timedelta(seconds=1),
        image_bytes=png(64, 48),
    )
    args.update(overrides)
    return pipeline.process_frame(**args)


def test_pipeline_produces_normalised_evidence_with_provenance() -> None:
    pipeline = _pipeline(
        detector=FakeDetector([RawDetection("door", 0.8, (0, 0, 32, 24))]),
        ocr=FakeOcr([RawOcrLine("EXIT", 0.9, (0, 0, 16, 8), language="en")]),
    )
    result = _run(pipeline)
    assert result.status == "complete" and result.issues == ()
    evidence = result.evidence
    assert evidence.storage_ref is None  # never persists raw frames
    assert evidence.detections[0].label == "door" and evidence.ocr_lines[0].text == "EXIT"
    assert evidence.provenance.detection.status == "ok"
    assert evidence.provenance.ocr.model_version == "t1"
    assert (evidence.provenance.processed_width, evidence.provenance.processed_height) == (64, 48)


def test_pipeline_drops_detections_below_configured_storage_threshold() -> None:
    pipeline = _pipeline(
        detector=FakeDetector([
            RawDetection("chair", 0.49, (0, 0, 16, 16)),
            RawDetection("person", 0.51, (16, 0, 32, 16)),
        ]),
        detection_config=DetectionConfig(min_confidence=0.5),
    )
    result = _run(pipeline)
    assert [d.label for d in result.evidence.detections] == ["person"]
    assert result.evidence.provenance.detection.min_confidence == 0.5


def test_pipeline_skips_ocr_when_live_sampling_policy_defers_it() -> None:
    ocr = FakeOcr([RawOcrLine("EXIT", 0.9, (0, 0, 16, 8), language="en")])
    result = _run(_pipeline(detector=FakeDetector(), ocr=ocr), run_ocr=False)
    assert result.status == "complete"
    assert result.issues == ()
    assert result.evidence.ocr_lines == []
    assert result.evidence.provenance.ocr.status == "skipped"
    assert result.evidence.provenance.ocr.issue == "cadence_5s"
    assert ocr.calls == 0


def test_first_ocr_call_gets_longer_warmup_timeout_once() -> None:
    class RecordingExecutor:
        def __init__(self) -> None:
            self.timeouts: list[float | None] = []

        def run(self, fn, *args, timeout):
            self.timeouts.append(timeout)
            return fn(*args)

    executor = RecordingExecutor()
    pipeline = _pipeline(
        detector=FakeDetector(),
        ocr=FakeOcr([RawOcrLine("EXIT", 0.9, (0, 0, 16, 8), language="en")]),
        executor=executor,
        step_timeout_seconds=10.0,
        ocr_first_call_timeout_seconds=30.0,
    )
    _run(pipeline)
    _run(pipeline)
    ocr_timeouts = [timeout for timeout in executor.timeouts if timeout in (10.0, 30.0)]
    assert ocr_timeouts.count(30.0) == 1
    assert ocr_timeouts[-1] == 10.0


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        (dict(consent=consent(camera=False)), "Camera consent"),
        (dict(session_active=False), "not active"),
        # The schema already rejects this; model_construct tests the pipeline's own guard.
        (
            dict(consent=ConsentRecord.model_construct(**{**consent().model_dump(), "media_persistence": True})),
            "persistence",
        ),
    ],
)
def test_pipeline_refuses_without_consent_before_reading_bytes(overrides, message) -> None:
    detector = FakeDetector()
    with pytest.raises(ConsentRequired, match=message):
        _run(_pipeline(detector=detector), image_bytes=b"not even an image", **overrides)


def test_without_decoder_no_evidence_is_fabricated() -> None:
    result = VisionPipeline(detector=FakeDetector(), clock=lambda: NOW).process_frame(
        session_id=uuid4(), consent=consent(), session_active=True,
        captured_at=NOW, image_bytes=png(64, 48),
    )
    assert result.status == "unavailable" and result.evidence is None
    assert result.issues == ("decoder_unavailable",)


def test_unavailable_ocr_is_recorded_not_reported_as_no_text() -> None:
    result = _run(_pipeline(detector=FakeDetector(), ocr=FakeOcr(error=ProviderUnavailable("x"))))
    assert result.status == "partial" and "ocr_unavailable" in result.issues
    assert result.evidence.provenance.ocr.status == "unavailable"
    frame = EvidenceFrame.from_frame_evidence(result.evidence)
    assert frame.ocr_status == "unavailable" and frame.detection_status == "ok"


def test_invalid_detector_output_is_discarded_and_marked_failed(caplog) -> None:
    pipeline = _pipeline(
        detector=FakeDetector([RawDetection("unicorn", 0.99, (0, 0, 5, 5))]),
        ocr=FakeOcr(),
    )
    result = _run(pipeline)
    assert result.evidence.detections == []
    assert result.evidence.provenance.detection.status == "failed"
    assert "unicorn" not in caplog.text


def test_nothing_ran_means_no_evidence() -> None:
    result = _run(_pipeline())
    assert result.status == "unavailable" and result.evidence is None
    assert set(result.issues) == {"detector_not_configured", "ocr_not_configured"}


def test_ocr_language_not_loaded_is_unavailable() -> None:
    pipeline = _pipeline(
        detector=FakeDetector(),
        ocr=FakeOcr(languages=frozenset({"en"})),
        ocr_config=OcrConfig(languages=frozenset({"en", "ar"})),
    )
    result = _run(pipeline)
    assert "ocr_language_unsupported" in result.issues


def test_invalid_image_is_rejected_by_pipeline() -> None:
    with pytest.raises(ImageValidationError):
        _run(_pipeline(detector=FakeDetector()), image_bytes=b"\x89PNG\r\n\x1a\nbroken")


def test_legacy_evidence_without_provenance_still_works() -> None:
    legacy = FrameEvidence(frame_id=uuid4(), session_id=uuid4(), captured_at=NOW)
    frame = EvidenceFrame.from_frame_evidence(legacy)
    assert frame.ocr_status is None and frame.detection_status is None


def test_real_adapters_refuse_missing_local_models_without_downloading(tmp_path) -> None:
    with pytest.raises(ProviderUnavailable):
        YoloDetector("yolov8n.pt")  # bare name would trigger a download: refused
    with pytest.raises(ProviderUnavailable):
        YoloDetector(tmp_path / "missing.pt")
    with pytest.raises(ProviderUnavailable):
        PaddleOcrEngine(language="fr", det_model_dir=str(tmp_path), rec_model_dir=str(tmp_path))
    with pytest.raises(ProviderUnavailable):
        PaddleOcrEngine(language="en", det_model_dir="rel/dir", rec_model_dir="rel/dir")
