"""Task 65 — safe degradation when the configured VLM raises unexpectedly.

Distinguishes:
  * Normal grounded/mock answers (provider handles empty evidence).
  * Unexpected provider failure → grounded fallback with high uncertainty.

Does not invent scene content; uses the same ``GroundedTemplateProvider`` path as
``local_llm`` fallback, with ``reason_code=vlm_unavailable``.
"""

from __future__ import annotations

import logging

from app.core.exceptions import ServiceUnavailableError
from app.schemas.evidence import Uncertainty
from app.schemas.vlm import QuestionContext, VlmAnswerDraft
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.protocol import VlmProvider

logger = logging.getLogger(__name__)

# Degraded-mode label (bonus B-11). Arabic is a DRAFT pending native-speaker review.
LIMITED_ANSWER_PREFIX = {
    "en": "Limited answer, the answer model is unavailable. ",
    "ar": "إجابة محدودة، نموذج الإجابة غير متاح. ",
}


def generate_answer_with_degradation(
    vlm: VlmProvider,
    context: QuestionContext,
    *,
    grounded: GroundedTemplateProvider,
    fail_closed: bool = False,
) -> VlmAnswerDraft:
    """Call ``vlm``; on unexpected errors return an honest high-uncertainty draft."""
    try:
        return vlm.generate_answer(context)
    except ServiceUnavailableError:
        raise
    except Exception as exc:
        logger.warning(
            "question: VLM %s failed (%s)",
            getattr(vlm, "provider_name", type(vlm).__name__),
            type(exc).__name__,
        )
        if fail_closed:
            raise ServiceUnavailableError(
                "The answer model is temporarily unavailable.",
                error="vlm_unavailable",
                retry_after_seconds=5,
            ) from exc
        draft = grounded.generate_answer(context)
        # No frames in context → keep honest empty-evidence uncertainty.
        if not context.evidence_frames:
            return draft.model_copy(update={"used_fallback": True})
        # Spoken label: users hear answer_text via TTS, not the uncertainty metadata.
        prefix = LIMITED_ANSWER_PREFIX.get(draft.language, LIMITED_ANSWER_PREFIX["en"])
        return VlmAnswerDraft(
            answer_text=prefix + draft.answer_text,
            language=draft.language,
            uncertainty=Uncertainty(
                level="high",
                reason_code="vlm_unavailable",
                message="The answer model failed; this response uses evidence-only templates.",
            ),
            evidence_refs=draft.evidence_refs,
            provider_name=draft.provider_name,
            used_fallback=True,
        )
