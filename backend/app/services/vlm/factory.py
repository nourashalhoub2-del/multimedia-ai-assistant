"""VLM provider factory.

mock      : rule-based development mock (default; English only).
grounded  : deterministic evidence templates, English + draft Arabic (opt-in). Not a model.
local_llm : local OpenAI-compatible LLM over structured evidence (opt-in; NOT VERIFIED),
            with grounded fallback.
local_smol: local SmolVLM-256M vision provider (Task 42; NOT VERIFIED without weights).
local_qwen: optional local Qwen3-VL-2B-Instruct vision provider (OFF by default; same
            grounding/format/abstention rules as local_smol).
"""

from __future__ import annotations

import logging

from app.config import Settings
from app.core.exceptions import AppError
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.local_llm_provider import LocalLlmProvider
from app.services.vlm.mock_provider import MockVlmProvider
from app.services.vlm.protocol import VlmProvider
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.qwen_vl_provider import QwenVlProvider, validate_qwen_vl_model_path
from app.services.vlm.smol_vlm_provider import SmolVlmProvider, validate_smol_vlm_model_path


logger = logging.getLogger(__name__)


def effective_vlm_provider_key(settings: Settings) -> str:
    """Provider actually used. Tasks 48/65: the rule-based ``mock`` is development-only;
    outside APP_ENV=development/test it is replaced by evidence-only ``grounded``
    templates so production never serves mock rule answers."""
    key = settings.vlm_provider.strip().lower()
    if key == "mock" and not settings.is_local_environment:
        return "grounded"
    return key


def create_vlm_provider(
    settings: Settings,
    *,
    image_cache: EphemeralVlmFrameCache | None = None,
) -> VlmProvider:
    provider_key = effective_vlm_provider_key(settings)
    if provider_key != settings.vlm_provider.strip().lower():
        logger.warning(
            "VLM_PROVIDER=mock is development-only; APP_ENV=%s uses 'grounded' evidence templates",
            settings.app_env,
        )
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
    if provider_key == "local_smol":
        try:
            path = validate_smol_vlm_model_path(settings.smol_vlm_model_path)
        except ValueError as exc:
            raise AppError(
                f"VLM provider 'local_smol' is misconfigured: {exc}",
                error="vlm_provider_unavailable",
            ) from exc
        return SmolVlmProvider(
            path,
            timeout_seconds=float(settings.vlm_timeout_seconds),
            max_new_tokens=settings.smol_vlm_max_new_tokens,
            image_cache=image_cache,
        )
    if provider_key == "local_qwen":
        try:
            path = validate_qwen_vl_model_path(settings.qwen_vl_model_path)
        except ValueError as exc:
            raise AppError(
                f"VLM provider 'local_qwen' is misconfigured: {exc}",
                error="vlm_provider_unavailable",
            ) from exc
        return QwenVlProvider(
            path,
            timeout_seconds=float(settings.vlm_timeout_seconds),
            max_new_tokens=settings.qwen_vl_max_new_tokens,
            image_cache=image_cache,
        )
    raise AppError(
        f"VLM provider '{settings.vlm_provider}' is not available. "
        "Use VLM_PROVIDER=mock (default), grounded, local_llm, local_smol, or local_qwen.",
        error="vlm_provider_unavailable",
    )
