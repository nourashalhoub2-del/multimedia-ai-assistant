"""VLM provider factory.

mock      : rule-based development mock (default; English only).
grounded  : deterministic evidence templates, English + draft Arabic (opt-in). Not a model.
local_llm : local OpenAI-compatible LLM over structured evidence (opt-in; NOT VERIFIED),
            with grounded fallback.
"""

from __future__ import annotations

from app.config import Settings
from app.core.exceptions import AppError
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.local_llm_provider import LocalLlmProvider
from app.services.vlm.mock_provider import MockVlmProvider
from app.services.vlm.protocol import VlmProvider


def create_vlm_provider(settings: Settings) -> VlmProvider:
    provider_key = settings.vlm_provider.strip().lower()
    if provider_key == "mock":
        return MockVlmProvider(
            ocr_confidence_threshold=settings.mock_ocr_confidence_threshold,
            detection_confidence_threshold=settings.mock_detection_confidence_threshold,
        )
    if provider_key == "grounded":
        return GroundedTemplateProvider()
    if provider_key == "local_llm":
        try:
            return LocalLlmProvider(
                base_url=settings.local_llm_url,
                model=settings.local_llm_model,
                timeout_seconds=float(settings.vlm_timeout_seconds),
            )
        except ValueError as exc:
            raise AppError(
                f"VLM provider 'local_llm' is misconfigured: {exc}",
                error="vlm_provider_unavailable",
            ) from exc
    raise AppError(
        f"VLM provider '{settings.vlm_provider}' is not available. "
        "Use VLM_PROVIDER=mock (default), grounded or local_llm.",
        error="vlm_provider_unavailable",
    )
