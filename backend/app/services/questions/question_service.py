"""POST /questions orchestration (evidence → VLM → persist)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

from app.config import Settings
from app.core.datetime_utils import utc_now
from app.core.exceptions import UnsupportedLanguageError
from app.schemas.evidence import FrameEvidence
from app.schemas.questions import QuestionCreate, QuestionResponse
from app.services.grounding.intent import classify, classify_with_target, parse_time_window
from app.services.memory.query import ObservationQuery
from app.services.memory.visual_memory import VisualMemory
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.storage.memory_store import SessionStore
from app.services.vlm.protocol import VlmProvider

_EVIDENCE_LIMIT = 20
_RETRIEVAL_LIMIT = 5  # extra full-session matches per question (bounded context)
logger = logging.getLogger(__name__)


def supported_answer_languages(settings: Settings) -> frozenset[str]:
    """Languages the configured VLM can produce answers in."""
    key = settings.vlm_provider.strip().lower()
    if key in ("grounded", "local_llm"):
        return frozenset({"en", "ar"})  # Arabic templates: draft, pending review (L2)
    return frozenset({"en"})  # mock (and anything unknown): English only


class QuestionService:
    def __init__(
        self,
        *,
        store: SessionStore,
        vlm: VlmProvider,
        settings: Settings,
        visual_memory: VisualMemory | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._store = store
        self._vlm = vlm
        self._settings = settings
        self._memory = visual_memory
        self._clock = clock

    def _retrieve(self, body: QuestionCreate, recent: list[FrameEvidence]) -> list[FrameEvidence]:
        """Full-session memory search for object/time questions (bounded, session-scoped).

        Only runs for history/find/count questions that name an object, or history
        questions with a time window. Returns frames NOT already in ``recent``.
        """
        if self._memory is None:
            return []
        vocabulary = {d.label for e in recent for d in e.detections}
        intent, target = classify_with_target(body.question_text, vocabulary)
        window = parse_time_window(body.question_text) if intent == "history" else None
        since = self._clock() - window if window is not None else None
        if target is not None and intent in ("history", "find", "count"):
            query = ObservationQuery(labels=(target,), since=since, limit=_RETRIEVAL_LIMIT)
        elif intent == "history" and since is not None:
            query = ObservationQuery(since=since, limit=_RETRIEVAL_LIMIT)
        else:
            return []
        try:
            page = self._memory.query(body.session_id, query)
        except Exception as exc:  # noqa: BLE001 - retrieval is best-effort; answer from recent evidence
            logger.warning("question: memory retrieval failed (%s)", type(exc).__name__)
            return []
        seen = {e.frame_id for e in recent}
        return [e for e in page.observations if e.frame_id not in seen]

    def _retrieve_semantic(
        self, body: QuestionCreate, recent: list[FrameEvidence]
    ) -> tuple[list[FrameEvidence], dict]:
        """pgvector cosine search within the session using a recent frame embedding as anchor."""
        if self._memory is None:
            return [], {}
        intent = classify(body.question_text)
        if intent not in ("similar", "history", "change"):
            return [], {}
        anchor = next((e for e in recent if e.clip_embedding), None)
        if anchor is None or anchor.clip_embedding is None:
            return [], {}
        window = parse_time_window(body.question_text)
        bounds: dict[str, datetime] = {}
        if window is not None:
            now = self._clock()
            bounds = {"since": now - window, "until": now}
        try:
            hits = self._memory.search_similar(
                body.session_id, anchor.clip_embedding, limit=_RETRIEVAL_LIMIT, **bounds
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("question: semantic retrieval failed (%s)", type(exc).__name__)
            return [], {}
        seen = {e.frame_id for e in recent}
        scores: dict = {}
        for h in hits:
            scores[h.frame_id] = max(0.0, min(1.0, 1.0 - (h.distance / 2.0)))
        frame_ids = [h.frame_id for h in hits if h.frame_id not in seen]
        if not frame_ids and not scores:
            return [], {}
        if not frame_ids:
            return [], scores
        try:
            frames = self._memory.fetch_observations(body.session_id, frame_ids)
        except Exception as exc:  # noqa: BLE001
            logger.warning("question: semantic fetch failed (%s)", type(exc).__name__)
            return [], {}
        frames = [f for f in frames if f.session_id == body.session_id]
        return frames, scores

    def answer_question(self, body: QuestionCreate) -> QuestionResponse:
        allowed = supported_answer_languages(self._settings)
        if body.language not in allowed:
            raise UnsupportedLanguageError(
                f"Language '{body.language}' is not supported by the current VLM "
                f"({self._settings.vlm_provider}). "
                "Use language 'en', or VLM_PROVIDER=grounded/local_llm for 'ar'. "
                "French is not supported."
            )

        stored = self._store.list_recent_frame_evidence(
            body.session_id, limit=_EVIDENCE_LIMIT
        )
        retrieved = self._retrieve(body, stored)
        semantic, relevance = self._retrieve_semantic(body, stored)
        retrieved_ids = {e.frame_id for e in retrieved}
        semantic = [e for e in semantic if e.frame_id not in retrieved_ids]
        merged_retrieved = [*retrieved, *semantic]
        pinned: list = []
        seen_pin: set = set()
        for fid in list(relevance.keys()) + [e.frame_id for e in merged_retrieved]:
            if fid not in seen_pin:
                seen_pin.add(fid)
                pinned.append(fid)
        evidence_frames = []
        for evidence in stored:
            evidence_frames.append(
                EvidenceFrame.from_frame_evidence(
                    evidence, relevance_score=relevance.get(evidence.frame_id)
                )
            )
        for evidence in merged_retrieved:
            evidence_frames.append(
                EvidenceFrame.from_frame_evidence(
                    evidence, relevance_score=relevance.get(evidence.frame_id)
                )
            )
        context = QuestionContext(
            session_id=body.session_id,
            question_text=body.question_text,
            language=body.language,
            evidence_frames=evidence_frames,
            retrieved_frame_ids=pinned,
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

