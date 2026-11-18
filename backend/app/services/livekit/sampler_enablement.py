"""Startup checks for LiveKit frame sampler (Task 27)."""

from __future__ import annotations

from app.config import Settings
from app.services.livekit.token import livekit_is_configured


def validate_livekit_frame_sampler(settings: Settings) -> None:
    if not settings.livekit_frame_sampler_enabled:
        return
    if not settings.is_local_environment:
        raise RuntimeError(
            "LIVEKIT_FRAME_SAMPLER_ENABLED is only permitted when APP_ENV is "
            "development or test until the stream consumer is team-approved."
        )
    if not settings.media_streaming_enabled:
        raise RuntimeError(
            "LIVEKIT_FRAME_SAMPLER_ENABLED requires MEDIA_STREAMING_ENABLED=true."
        )
    if not settings.frame_ingestion_enabled:
        raise RuntimeError(
            "LIVEKIT_FRAME_SAMPLER_ENABLED requires FRAME_INGESTION_ENABLED=true."
        )
    if not livekit_is_configured(settings):
        raise RuntimeError(
            "LIVEKIT_FRAME_SAMPLER_ENABLED requires LIVEKIT_URL, LIVEKIT_API_KEY, "
            "and LIVEKIT_API_SECRET."
        )
    interval = settings.livekit_sample_interval_ms
    if not (1000 <= interval <= 60_000):
        raise RuntimeError(
            "LIVEKIT_SAMPLE_INTERVAL_MS must be between 1000 and 60000 (at most 1 FPS)."
        )
    if settings.livekit_sample_queue_max < 1 or settings.livekit_sample_queue_max > 32:
        raise RuntimeError("LIVEKIT_SAMPLE_QUEUE_MAX must be between 1 and 32.")
    if not (interval <= settings.livekit_ocr_interval_ms <= 60_000):
        raise RuntimeError(
            "LIVEKIT_OCR_INTERVAL_MS must be between LIVEKIT_SAMPLE_INTERVAL_MS and 60000."
        )
