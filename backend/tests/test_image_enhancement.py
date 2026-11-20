"""Bonus 2 — image enhancement steps and only-when-flagged pipeline wiring (synthetic pixels)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import numpy as np
import pytest

from app.config import Settings
from app.schemas.sessions import ConsentRecord
from app.services.inference_gate import GATE
from app.services.vision import enhancement as enh
from app.services.vision.decoder import frame_quality
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import DetectionConfig, OcrConfig, RawDetection

NOW = datetime(2026, 11, 21, 3, 0, tzinfo=timezone.utc)
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)


def _scene(seed: int = 0, size: int = 64) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = np.zeros((size, size, 3), dtype=np.uint8)
    base[: size // 2] = (200, 60, 40)
    base[size // 2:] = (30, 120, 220)
    base[size // 4: size // 2, size // 4: 3 * size // 4] = 255
    noise = rng.integers(0, 20, base.shape)
    return np.clip(base.astype(int) + noise, 0, 255).astype(np.uint8)


def _decoded(rgb: np.ndarray) -> DecodedImage:
    return DecodedImage(rgb.shape[1], rgb.shape[0], np.ascontiguousarray(rgb).tobytes())


def _blur(rgb: np.ndarray, passes: int = 4) -> np.ndarray:
    img = rgb.astype(float)
    for _ in range(passes):
        img = (np.roll(img, 1, 0) + np.roll(img, -1, 0) + np.roll(img, 1, 1) + np.roll(img, -1, 1) + img) / 5
    return np.clip(img, 0, 255).astype(np.uint8)


# ----- steps ---------------------------------------------------------------------------------

def test_lab_round_trip_is_close() -> None:
    rgb = _scene()
    back = enh.lab_to_rgb(enh.rgb_to_lab(rgb))
    assert np.abs(back.astype(int) - rgb.astype(int)).max() <= 1


def test_clahe_spreads_a_narrow_histogram() -> None:
    channel = (np.arange(64 * 64).reshape(64, 64) % 20 + 10).astype(np.uint8)  # values 10..29
    out = enh.clahe(channel)
    assert out.dtype == np.uint8 and out.shape == channel.shape
    assert out.std() > channel.std() * 2


def test_adaptive_gamma_brightens_only_dark_channels() -> None:
    dark = np.full((8, 8), 30, dtype=np.uint8)
    assert enh.adaptive_gamma(dark).mean() > dark.mean()
    bright = np.full((8, 8), 200, dtype=np.uint8)
    assert np.array_equal(enh.adaptive_gamma(bright), bright)


def test_clahe_gamma_brightens_a_dark_frame() -> None:
    dark = (_scene() * 0.12).astype(np.uint8)
    out = enh.clahe_gamma(dark)
    assert out.shape == dark.shape
    assert out.mean() > dark.mean() * 2


def test_unsharp_increases_sharpness_mildly() -> None:
    blurry = _blur(_scene())
    before = frame_quality(_decoded(blurry)).sharpness
    out = enh.unsharp_mask(blurry)
    after = frame_quality(_decoded(out)).sharpness
    assert after > before
    assert np.abs(out.astype(int) - blurry.astype(int)).mean() < 15  # mild


# ----- only-when-flagged --------------------------------------------------------------------

def test_plan_is_empty_for_a_clean_frame() -> None:
    plan = enh.plan_enhancement((), _scene())
    assert plan.label is None and not plan.clahe_gamma and not plan.unsharp


@pytest.mark.parametrize(
    ("issues", "label"),
    [
        (("image_too_dark",), "clahe+gamma"),
        (("image_blurry",), "unsharp"),
        (("image_too_dark", "image_blurry"), "clahe+gamma+unsharp"),
        (("image_overexposed",), None),
    ],
)
def test_plan_follows_quality_flags(issues, label) -> None:
    assert enh.plan_enhancement(issues, _scene()).label == label


def test_low_contrast_triggers_clahe_without_a_dark_flag() -> None:
    flat = np.full((32, 32, 3), 128, dtype=np.uint8)
    flat[::4] = 135
    assert enh.plan_enhancement((), flat).label == "clahe+gamma"
    assert enh.plan_enhancement(("image_overexposed",), flat).label is None


def test_enhance_returns_copy_and_leaves_original_untouched() -> None:
    original = _decoded((_scene() * 0.1).astype(np.uint8))
    snapshot = bytes(original.rgb)
    out = enh.enhance(original, enh.EnhancementPlan(clahe_gamma=True, unsharp=False))
    assert out is not original and out.rgb != snapshot
    assert original.rgb == snapshot
    assert enh.enhance(original, enh.EnhancementPlan(False, False)) is original


# ----- pipeline wiring ----------------------------------------------------------------------

class _Decoder:
    name = version = "fake/1"

    def __init__(self, decoded: DecodedImage) -> None:
        self.decoded = decoded

    def decode(self, data, plan):
        return self.decoded


class _RecordingDetector:
    name, model_version, labels = "fake-det", "v1", frozenset({"chair"})

    def __init__(self) -> None:
        self.seen: list[bytes] = []

    def detect(self, image: DecodedImage):
        self.seen.append(image.rgb)
        return [RawDetection("chair", 0.9, (0, 0, image.width / 2, image.height / 2))]


def _run(decoded: DecodedImage, enhancer):
    from tests.test_vision_pipeline import png

    detector = _RecordingDetector()
    pipeline = VisionPipeline(
        detector=detector,
        decoder=_Decoder(decoded),
        detection_config=DetectionConfig(min_confidence=0.1),
        ocr_config=OcrConfig(min_confidence=0.1, languages=frozenset({"en"})),
        clock=lambda: NOW,
        quality_fn=frame_quality,
        enhancer=enhancer,
    )
    result = pipeline.process_frame(
        session_id=uuid4(), consent=CONSENT, session_active=True, captured_at=NOW,
        image_bytes=png(decoded.width, decoded.height),
    )
    return result, detector


def test_pipeline_enhances_dark_frame_for_detection_and_keeps_original_preview() -> None:
    dark = _decoded((_scene() * 0.08).astype(np.uint8))
    before = GATE.stats()["calls"].get("enhance", 0)
    result, detector = _run(dark, enh.ImageEnhancer())
    assert "image_too_dark" in result.quality_issues
    expected = "clahe+gamma+unsharp" if "image_blurry" in result.quality_issues else "clahe+gamma"
    assert result.evidence.provenance.enhancement == expected
    assert detector.seen[0] != dark.rgb  # detector got the enhanced copy
    assert result.preview_rgb[0] == dark.rgb  # original kept for preview/VLM
    assert "enhance" in result.timings_ms
    assert GATE.stats()["calls"].get("enhance", 0) == before + 1


def test_pipeline_leaves_clean_frame_alone() -> None:
    clean = _decoded(_scene())
    result, detector = _run(clean, enh.ImageEnhancer())
    assert result.quality_issues == ()
    assert result.evidence.provenance.enhancement is None
    assert detector.seen[0] == clean.rgb


def test_pipeline_without_enhancer_never_enhances() -> None:
    dark = _decoded((_scene() * 0.08).astype(np.uint8))
    result, detector = _run(dark, None)
    assert result.evidence.provenance.enhancement is None
    assert detector.seen[0] == dark.rgb


def test_enhancer_failure_falls_back_to_original() -> None:
    class Broken:
        def apply(self, image, issues):
            raise RuntimeError("boom")

    dark = _decoded((_scene() * 0.08).astype(np.uint8))
    result, detector = _run(dark, Broken())
    assert result.evidence.provenance.enhancement is None
    assert detector.seen[0] == dark.rgb


def test_setting_is_off_by_default() -> None:
    assert Settings.model_fields["image_enhancement_enabled"].default is False
