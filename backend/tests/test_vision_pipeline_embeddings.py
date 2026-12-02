"""Vision pipeline embedding step (fake provider; no torch)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.schemas.sessions import ConsentRecord
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import DetectionConfig, OcrConfig


class _FakeDecoder:
    name = "fake"
    version = "fake/1"

    def __init__(self, decoded: DecodedImage) -> None:
        self._decoded = decoded

    def decode(self, data: bytes, plan) -> DecodedImage:
        return self._decoded


class _FakeDetector:
    name = "fake-det"
    model_version = "v1"
    labels = frozenset({"chair"})

    def detect(self, decoded: DecodedImage):
        from app.services.vision.providers import RawDetection

        return [RawDetection(label="chair", confidence=0.9, x_min=0.1, y_min=0.1, x_max=0.5, y_max=0.5)]


class _FakeEmbedder:
    name = "fake-clip"
    dimensions = 512
    model_version = "fake-clip/v1"

    def embed_rgb(self, rgb: bytes, width: int, height: int) -> list[float]:
        assert len(rgb) == width * height * 3
        out = [0.0] * 512
        out[0] = 1.0
        return out


NOW = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)
RGB = b"\x80" * (64 * 64 * 3)
DECODED = DecodedImage(64, 64, RGB)


def _png(width: int = 64, height: int = 64) -> bytes:
    from tests.test_vision_pipeline import png

    return png(width, height)


def test_pipeline_attaches_embedding_when_embedder_configured() -> None:
    pipeline = VisionPipeline(
        detector=_FakeDetector(),
        embedder=_FakeEmbedder(),
        embedding_dimensions=512,
        decoder=_FakeDecoder(DECODED),
        detection_config=DetectionConfig(min_confidence=0.1),
        ocr_config=OcrConfig(min_confidence=0.1, languages=frozenset({"en"})),
        clock=lambda: NOW,
    )
    sid = uuid4()
    result = pipeline.process_frame(
        session_id=sid,
        consent=CONSENT,
        session_active=True,
        captured_at=NOW,
        image_bytes=_png(),
    )
    assert result.evidence is not None
    assert result.evidence.clip_embedding is not None
    assert len(result.evidence.clip_embedding) == 512
    assert result.evidence.provenance is not None
    assert result.evidence.provenance.embedding is not None
    assert result.evidence.provenance.embedding.status == "ok"
    assert "embedding" in result.timings_ms


def test_pipeline_succeeds_with_embedding_only_step() -> None:
    pipeline = VisionPipeline(
        embedder=_FakeEmbedder(),
        embedding_dimensions=512,
        decoder=_FakeDecoder(DECODED),
        clock=lambda: NOW,
    )
    sid = uuid4()
    result = pipeline.process_frame(
        session_id=sid,
        consent=CONSENT,
        session_active=True,
        captured_at=NOW,
        image_bytes=_png(),
    )
    assert result.status in {"complete", "partial"}
    assert result.evidence is not None
    assert result.evidence.clip_embedding[0] == pytest.approx(1.0)
