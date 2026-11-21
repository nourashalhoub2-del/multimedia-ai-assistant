"""POST /questions orchestration (evidence → VLM → persist).

Evidence is always loaded from the session store (memory or Postgres) after the
vision ingestion pipeline has written ``FrameEvidence`` rows. The configured
``VlmProvider`` (default ``mock``) only phrases answers; it does not run YOLO/OCR.
Use ``GET /api/v1/capabilities`` ``answer_provider`` to see which answer backend
is active — it is never implied by vision detector/OCR ``ready`` states alone.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

from app.config import Settings
from app.core.datetime_utils import utc_now
from app.schemas.evidence import EvidenceRef, FrameEvidence, Uncertainty
from app.schemas.questions import QuestionCreate, QuestionResponse
from app.services.vision.embeddings.validation import InvalidEmbeddingVector
from app.services.questions.answer_language_policy import ensure_answer_language_allowed
from app.services.grounding.intent import classify, parse_time_window
from app.services.vision.color_brightness import describe_appearance
from app.services.questions.retrieval_router import plan_question_retrieval
from app.services.memory.visual_memory import VisualMemory
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.storage.memory_store import SessionStore
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.protocol import VlmProvider
from app.services.questions.vlm_degradation import generate_answer_with_degradation

_EVIDENCE_LIMIT = 20
_RETRIEVAL_LIMIT = 5  # extra full-session matches per question (bounded context)
logger = logging.getLogger(__name__)


class QuestionService:
    def __init__(
        self,
        *,
        store: SessionStore,
        vlm: VlmProvider,
        settings: Settings,
        visual_memory: VisualMemory | None = None,
        clock: Callable[[], datetime] = utc_now,
        prepare_current_text: Callable[[object], object] | None = None,
        analyze_current_frame: Callable[[object], object | None] | None = None,
    ) -> None:
        self._store = store
        self._vlm = vlm
        self._settings = settings
        self._memory = visual_memory
        self._clock = clock
        self._prepare_current_text = prepare_current_text
        self._analyze_current_frame = analyze_current_frame

    def _retrieve(self, body: QuestionCreate, recent: list[FrameEvidence]) -> tuple[list[FrameEvidence], bool]:
        """Full-session memory search for object/time questions (bounded, session-scoped).

        Only runs for history/find/count questions that name an object, or history
        questions with a time window. Returns frames NOT already in ``recent``.
        """
        if self._memory is None:
            return [], False
        vocabulary = frozenset(d.label for e in recent for d in e.detections)
        plan = plan_question_retrieval(
            body.question_text,
            detection_vocabulary=vocabulary,
            now=self._clock(),
            retrieval_limit=_RETRIEVAL_LIMIT,
        )
        if not plan.run_visual_memory_query or plan.observation_query is None:
            return [], False
        try:
            page = self._memory.query(body.session_id, plan.observation_query)
        except Exception as exc:  # noqa: BLE001 - retrieval is best-effort; answer from recent evidence
            logger.warning("question: memory retrieval failed (%s)", type(exc).__name__)
            return [], True
        seen = {e.frame_id for e in recent}
        return [e for e in page.observations if e.frame_id not in seen], False

    def _retrieve_semantic(
        self, body: QuestionCreate, recent: list[FrameEvidence]
    ) -> tuple[list[FrameEvidence], dict, bool]:
        """pgvector cosine search within the session using a recent frame embedding as anchor.

        Honors natural-language time windows (``parse_time_window``) via ``search_similar``
        ``since`` bound. Best-effort: failures leave answers to recent store evidence only.
        """
        if self._memory is None:
            return [], {}, False
        vocabulary = frozenset(d.label for e in recent for d in e.detections)
        time_window = parse_time_window(body.question_text)
        planning_now = self._clock() if time_window is not None else utc_now()
        plan = plan_question_retrieval(
            body.question_text,
            detection_vocabulary=vocabulary,
            now=planning_now,
            retrieval_limit=_RETRIEVAL_LIMIT,
        )
        if not plan.run_semantic_similarity:
            return [], {}, False
        anchor = next((e for e in recent if e.clip_embedding), None)
        if anchor is None or anchor.clip_embedding is None:
            return [], {}, False
        bounds: dict[str, object] = {"limit": _RETRIEVAL_LIMIT}
        if plan.semantic_since is not None:
            bounds["since"] = plan.semantic_since
        if time_window is not None:
            bounds["until"] = planning_now
        try:
            hits = self._memory.search_similar(
                body.session_id,
                anchor.clip_embedding,
                **bounds,
            )
        except InvalidEmbeddingVector as exc:
            logger.warning("question: semantic anchor embedding invalid (%s)", exc)
            return [], {}, True
        except Exception as exc:  # noqa: BLE001
            logger.warning("question: semantic retrieval failed (%s)", type(exc).__name__)
            return [], {}, True
        seen = {e.frame_id for e in recent}
        scores: dict = {}
        for h in hits:
            scores[h.frame_id] = max(0.0, min(1.0, 1.0 - (h.distance / 2.0)))
        frame_ids = [h.frame_id for h in hits if h.frame_id not in seen]
        if not frame_ids and not scores:
            return [], {}, False
        if not frame_ids:
            return [], scores, False
        try:
            frames = self._memory.fetch_observations(body.session_id, frame_ids)
        except Exception as exc:  # noqa: BLE001
            logger.warning("question: semantic fetch failed (%s)", type(exc).__name__)
            return [], {}, True
        frames = [f for f in frames if f.session_id == body.session_id]
        return frames, scores, False

    def answer_question(self, body: QuestionCreate) -> QuestionResponse:
        ensure_answer_language_allowed(self._settings, body.language)

        if classify(body.question_text) == "appearance" and self._analyze_current_frame is not None:
            analyzed = self._analyze_current_frame(body.session_id)
            if analyzed is not None:
                frame_id, captured_at, appearance = analyzed
                level = "medium" if appearance.mixed else "low"
                response = QuestionResponse(
                    answer_id=uuid4(),
                    session_id=body.session_id,
                    question_text=body.question_text,
                    answer_text=describe_appearance(appearance, body.question_text),
                    language=body.language,
                    uncertainty=Uncertainty(
                        level=level,
                        reason_code="mixed_central_colours" if appearance.mixed else None,
                        message="The central image region contains more than one prominent colour."
                        if appearance.mixed
                        else "Answer based on central image pixels.",
                    ),
                    evidence_refs=[EvidenceRef(frame_id=frame_id, captured_at=captured_at)],
                    created_at=utc_now(),
                )
                self._store.add_question_answer(response)
                return response

        if classify(body.question_text) == "read_text" and self._prepare_current_text is not None:
            try:
                self._prepare_current_text(body.session_id)
            except Exception as exc:  # noqa: BLE001 - answer from existing evidence on refresh failure
                logger.warning("question: OCR refresh failed (%s)", type(exc).__name__)

        stored = self._store.list_recent_frame_evidence(
            body.session_id, limit=_EVIDENCE_LIMIT
        )
        retrieved, memory_failed = self._retrieve(body, stored)
        semantic, relevance, semantic_failed = self._retrieve_semantic(body, stored)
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
        retrieval_notes: list[str] = []
        if memory_failed:
            retrieval_notes.append("visual_memory_query_failed")
        if semantic_failed:
            retrieval_notes.append("semantic_retrieval_failed")
        context = QuestionContext(
            session_id=body.session_id,
            question_text=body.question_text,
            language=body.language,
            evidence_frames=evidence_frames,
            retrieved_frame_ids=pinned,
            retrieval_notes=",".join(retrieval_notes) if retrieval_notes else None,
        )
        grounded = GroundedTemplateProvider(clock=self._clock)
        draft = generate_answer_with_degradation(
            self._vlm,
            context,
            grounded=grounded,
            fail_closed=self._settings.questions_vlm_fail_closed,
        )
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

