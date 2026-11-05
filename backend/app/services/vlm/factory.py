"""VLM provider factory."""

from __future__ import annotations

from app.config import Settings
from app.core.exceptions import AppError
from app.services.vlm.mock_provider import MockVlmProvider
from app.services.vlm.protocol import VlmProvider


def create_vlm_provider(settings: Settings) -> VlmProvider:
    provider_key = settings.vlm_provider.strip().lower()
    if provider_key == "mock":
        return MockVlmProvider(
            ocr_confidence_threshold=settings.mock_ocr_confidence_threshold,
            detection_confidence_threshold=settings.mock_detection_confidence_threshold,
        )
    raise AppError(
        f"VLM provider '{settings.vlm_provider}' is not available. "
        "Use VLM_PROVIDER=mock for local development.",
        error="vlm_provider_unavailable",
    )
