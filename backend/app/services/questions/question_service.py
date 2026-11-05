"""POST /questions orchestration (evidence → VLM → persist)."""

from __future__ import annotations

from uuid import uuid4

from app.config import Settings
from app.core.datetime_utils import utc_now
from app.core.exceptions import UnsupportedLanguageError
from app.schemas.questions import QuestionCreate, QuestionResponse
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.storage.memory_store import SessionStore
from app.services.vlm.protocol import VlmProvider

_EVIDENCE_LIMIT = 20


def supported_answer_languages(settings: Settings) -> frozenset[str]:
    """Languages the configured VLM can produce answers in."""
    if settings.vlm_provider.strip().lower() == "mock":
        return frozenset({"en"})
    return frozenset({"en", "fr", "ar"})


class QuestionService:
    def __init__(
        self,
        *,
        store: SessionStore,
        vlm: VlmProvider,
        settings: Settings,
    ) -> None:
        self._store = store
        self._vlm = vlm
        self._settings = settings

    def answer_question(self, body: QuestionCreate) -> QuestionResponse:
        allowed = supported_answer_languages(self._settings)
        if body.language not in allowed:
            raise UnsupportedLanguageError(
                f"Language '{body.language}' is not supported by the current VLM "
                f"({self._settings.vlm_provider}). "
                "Mock mode produces English answers only; use language 'en' or "
                "switch VLM provider when multilingual answers are available."
            )

        stored = self._store.list_recent_frame_evidence(
            body.session_id, limit=_EVIDENCE_LIMIT
        )
        evidence_frames = [
            EvidenceFrame.from_frame_evidence(evidence) for evidence in stored
        ]
        context = QuestionContext(
            session_id=body.session_id,
            question_text=body.question_text,
            language=body.language,
            evidence_frames=evidence_frames,
        )
        draft = self._vlm.generate_answer(context)
        response = QuestionResponse(
            answer_id=uuid4(),
            session_id=body.session_id,
            question_text=body.question_text,
            answer_text=draft.answer_text,
            language=draft.language,
            uncertainty=draft.uncertainty,
            evidence_refs=draft.evidence_refs,
            created_at=utc_now(),
        )
        self._store.add_question_answer(response)
        return response
