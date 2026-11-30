"""POST /questions orchestration (evidence → VLM → persist).

Historical evidence is loaded from the session store (memory or Postgres).
Current questions also use validated, session-local previews and completed
analysis stages before OCR/embedding/storage finish. The configured
``VlmProvider`` (default ``mock``) only phrases answers; it does not run YOLO/OCR.
Use ``GET /api/v1/capabilities`` ``answer_provider`` to see which answer backend
is active — it is never implied by vision detector/OCR ``ready`` states alone.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from datetime import datetime
from uuid import uuid4

from app.config import Settings
from app.core.datetime_utils import utc_now
from app.schemas.evidence import EvidenceRef, FrameEvidence, Uncertainty
from app.schemas.questions import QuestionCreate, QuestionResponse
from app.services.vision.embeddings.validation import InvalidEmbeddingVector
from app.services.questions.answer_language_policy import ensure_answer_language_allowed
from app.services.grounding.intent import classify, classify_with_target, parse_time_window
from app.services.vision.color_brightness import describe_appearance
from app.services.questions.retrieval_router import plan_question_retrieval
from app.services.memory.visual_memory import VisualMemory
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.storage.memory_store import SessionStore
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.protocol import VlmProvider
from app.services.questions.vlm_degradation import generate_answer_with_degradation
from app.services.questions.diagnostics import record, request_trace, diagnostic_logger, trace
from app.services.vlm.historical_scene import is_current_scene_question
from app.services.grounding.evidence import SelectionPolicy, select_evidence
from app.services.questions import history_trace
from app.services.vlm.historical_scene import is_historical_scene_question

_EVIDENCE_LIMIT = 20
_RETRIEVAL_LIMIT = 5  # extra full-session matches per question (bounded context)
logger = logging.getLogger(__name__)
# Explicitly allow only diagnostic request/frame UUIDs in this dedicated logger.
# Session identifiers and arbitrary content never enter it; access-log redaction
# remains installed and unchanged on all normal application loggers.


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
        wait_for_current_frame: Callable[[object], None] | None = None,
        current_frames: Callable[[object], list[FrameEvidence]] | None = None,
        filter_current_scene: Callable | None = None,
        diagnostics: Callable | None = None,
        door_assessment: Callable | None = None,
        recent_door_frames: Callable | None = None,
        historical_images=None,
        authorize_historical_images: Callable | None = None,
    ) -> None:
        self._store = store
        self._vlm = vlm
        self._settings = settings
        self._memory = visual_memory
        self._clock = clock
        self._prepare_current_text = prepare_current_text
        self._analyze_current_frame = analyze_current_frame
        self._wait_for_current_frame = wait_for_current_frame
        self._current_frames = current_frames
        self._filter_current_scene = filter_current_scene
        self._door_assessment = door_assessment
        self._recent_door_frames = recent_door_frames
        self._diagnostics = diagnostics
        self._historical_images = historical_images
        self._authorize_historical_images = authorize_historical_images

    def _retrieve(self, body: QuestionCreate, recent: list[FrameEvidence]) -> tuple[list[FrameEvidence], bool]:
        """Full-session memory search for object/time questions (bounded, session-scoped).

        Only runs for history/find/count questions that name an object, or history
        questions with a time window. Historical matches retain question-matched
        priority even when recent; other intents return only additional frames.
        """
        if self._memory is None:
            history_trace.emit("retrieval_unavailable", reason="visual_memory_not_configured")
            return [], False
        if self._historical_scene_enabled(body):
            from datetime import timedelta
            from app.services.memory.query import ObservationQuery
            now = self._clock()
            window = min(parse_time_window(body.question_text) or timedelta(seconds=180), timedelta(seconds=180))
            try:
                page = self._memory.query(body.session_id, ObservationQuery(
                    since=now-window, until=now-SelectionPolicy().current_window,
                    limit=_RETRIEVAL_LIMIT, stored_images_only=True))
                return list(page.observations), False
            except Exception:
                return [], True
        vocabulary = frozenset(d.label for e in recent for d in e.detections)
        plan = plan_question_retrieval(
            body.question_text,
            detection_vocabulary=vocabulary,
            now=self._clock(),
            retrieval_limit=_RETRIEVAL_LIMIT,
        )
        history_trace.emit("retrieval_plan", session_id=body.session_id, intent=plan.intent,
            routed_intent=plan.routed_intent, label=plan.target_label,
            run_memory=plan.run_visual_memory_query, run_semantic=plan.run_semantic_similarity,
            vocabulary=sorted(vocabulary), memory_backend=type(self._memory).__name__)
        if not plan.run_visual_memory_query or plan.observation_query is None:
            return [], False
        try:
            page = self._memory.query(body.session_id, plan.observation_query)
        except Exception as exc:  # noqa: BLE001 - retrieval is best-effort; answer from recent evidence
            history_trace.emit("retrieval_error", error_type=type(exc).__name__)
            logger.warning("question: memory retrieval failed (%s)", type(exc).__name__)
            return [], True
        if plan.routed_intent == "history":
            return list(page.observations), False
        seen = {e.frame_id for e in recent}
        return [e for e in page.observations if e.frame_id not in seen], False

    def _retrieve_semantic(
        self, body: QuestionCreate, recent: list[FrameEvidence]
    ) -> tuple[list[FrameEvidence], dict, bool]:
        """pgvector cosine search within the session using a recent frame embedding as anchor.

        Honors natural-language time windows (``parse_time_window``) via ``search_similar``
        ``since`` bound. Best-effort: failures leave answers to recent store evidence only.
        """
        if self._memory is None or self._historical_scene_enabled(body):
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

    def _historical_scene_enabled(self, body):
        return (self._settings.smol_vlm_historical_scenes_enabled
                and self._settings.vlm_provider == "local_smol"
                and is_historical_scene_question(body.question_text, body.language))

    def answer_question(self, body: QuestionCreate) -> QuestionResponse:
        with request_trace(body.session_id) as values:
            response = self._answer_question(body)
            values["selected_frame_id"] = str(response.evidence_refs[0].frame_id) if response.evidence_refs else None
            values["answer_reason"] = response.uncertainty.reason_code
            if response.evidence_refs:
                values["selected_capture_age_seconds"] = max(0.0, (self._clock()-response.evidence_refs[0].captured_at).total_seconds())
                if self._current_frames is not None and classify(body.question_text) != "historical_text":
                    ref = response.evidence_refs[0]
                    match = next((f for f in self._current_frames(body.session_id)
                                  if f.frame_id == ref.frame_id and f.captured_at == ref.captured_at), None)
                    if match is not None:
                        values["selected_image_available"] = True
                        values["selected_detection_status"] = match.provenance.detection.status if match.provenance else None
                        values["selected_ocr_status"] = match.provenance.ocr.status if match.provenance else None
            if self._diagnostics is not None:
                record(**self._diagnostics(body.session_id))
            return response

    def _answer_question(self, body: QuestionCreate) -> QuestionResponse:
        selection_started = time.perf_counter()
        ensure_answer_language_allowed(self._settings, body.language)
        route_reason = self._generation_route_reason(body)
        record(generation_eligibility_reason=route_reason,
               configured_answer_provider=self._settings.vlm_provider,
               active_answer_provider=getattr(self._vlm, "provider_name", type(self._vlm).__name__),
               selective_scenes_enabled=self._settings.smol_vlm_selective_scenes_enabled,
               historical_scenes_enabled=self._settings.smol_vlm_historical_scenes_enabled,
               scoped_four_threads_enabled=getattr(self._vlm, "_four_thread_scope", False))

        if classify(body.question_text) == "historical_text":
            from app.services.questions.historical_text import answer_historical_text
            response = answer_historical_text(body, self._memory, self._clock())
            response.answer_source = "template"
            response.generation_status = "not_requested"
            response.generation_eligibility_reason = route_reason
            self._store.add_question_answer(response)
            return response

        if self._wait_for_current_frame is not None and classify(body.question_text) in (
            "door_state", "scene", "find", "count", "spatial", "unknown",
        ):
            started = time.perf_counter()
            self._wait_for_current_frame(body.session_id)
            record(evidence_wait_ms=(time.perf_counter() - started) * 1000)

        if classify(body.question_text) == "appearance" and self._analyze_current_frame is not None:
            analyzed = self._analyze_current_frame(body.session_id)
            if analyzed is not None:
                frame_id, captured_at, appearance = analyzed
                level = "medium" if appearance.mixed else "low"
                response = QuestionResponse(
                    answer_source="template", generation_status="not_requested",
                    generation_eligibility_reason=route_reason,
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

        if classify(body.question_text) in ("read_text", "text_presence") and self._prepare_current_text is not None:
            try:
                self._prepare_current_text(body.session_id)
            except Exception as exc:  # noqa: BLE001 - answer from existing evidence on refresh failure
                logger.warning("question: OCR refresh failed (%s)", type(exc).__name__)

        stored = self._store.list_recent_frame_evidence(
            body.session_id, limit=_EVIDENCE_LIMIT
        )
        history_trace.frames("recent_store", stored, session_id=body.session_id, limit=_EVIDENCE_LIMIT,
            store_backend=type(self._store).__name__, intent=classify(body.question_text),
            current_cache_used=classify(body.question_text) in (
                "door_state", "scene", "find", "count", "spatial", "unknown", "read_text", "text_presence")
                and self._current_frames is not None)
        if self._current_frames is not None and classify(body.question_text) in (
            "door_state", "scene", "find", "count", "spatial", "unknown", "read_text", "text_presence",
        ):
            # Same-id progressive results supersede stored snapshots. Raw previews
            # are never inserted into historical memory or semantic retrieval.
            merged = {(f.frame_id, f.captured_at): f for f in stored}
            for frame in self._current_frames(body.session_id):
                if frame.session_id == body.session_id:
                    prior = merged.get((frame.frame_id, frame.captured_at))
                    # Near-duplicate refreshes can retain an id while replacing
                    # its capture. A cache read must never undo that refresh.
                    if prior is None or frame.captured_at >= prior.captured_at:
                        merged[(frame.frame_id, frame.captured_at)] = frame
            stored = sorted(merged.values(), key=lambda f: f.captured_at, reverse=True)[:_EVIDENCE_LIMIT]
        if self._diagnostics is not None:
            record(**self._diagnostics(body.session_id))
        if self._filter_current_scene is not None and classify(body.question_text) in (
            "door_state", "scene", "find", "count", "spatial", "unknown", "read_text", "text_presence",
        ):
            stored = self._filter_current_scene(body.session_id, stored)
        observed = [f for f in stored if -5 <= (self._clock() - f.captured_at).total_seconds()
                    <= SelectionPolicy().current_window.total_seconds()
                    and (f.provenance is None or f.provenance.detection.status == "ok")]
        record(selection_reason="completed_detection_available" if observed else "no_completed_detection",
               detection_ready=bool(observed),
               ocr_ready=any(f.provenance is None or f.provenance.ocr.status == "ok" for f in stored))
        retrieved, memory_failed = self._retrieve(body, stored)
        semantic, relevance, semantic_failed = self._retrieve_semantic(body, stored)
        retrieved_ids = {e.frame_id for e in retrieved}
        semantic = [e for e in semantic if e.frame_id not in retrieved_ids]
        merged_retrieved = [*retrieved, *semantic]
        history_trace.frames("retrieved_candidates", merged_retrieved, session_id=body.session_id,
            memory_failed=memory_failed, semantic_failed=semantic_failed)
        if self._filter_current_scene is not None and classify(body.question_text) in (
            "door_state", "scene", "find", "count", "spatial", "unknown", "read_text", "text_presence",
        ):
            # Retrieval must not reintroduce an earlier scene as current evidence.
            # Explicit historical/similarity questions keep their original path.
            merged_retrieved = self._filter_current_scene(body.session_id, merged_retrieved)
        pinned: list = []
        seen_pin: set = set()
        for fid in list(relevance.keys()) + [e.frame_id for e in merged_retrieved]:
            if fid not in seen_pin:
                seen_pin.add(fid)
                pinned.append(fid)
        # De-duplicate the context, not the retrieval matches used above to pin
        # relevant evidence. Otherwise a match inside the latest-20 page loses
        # priority and can be displaced by eight newer unrelated observations.
        evidence_by_capture = {
            (e.frame_id, e.captured_at): e for e in [*stored, *merged_retrieved]
        }
        if classify(body.question_text) == "door_state" and self._recent_door_frames is not None:
            frames = [f for f in self._recent_door_frames(body.session_id) if f.session_id == body.session_id]
            if self._filter_current_scene is not None:
                frames = self._filter_current_scene(body.session_id, frames)
            for frame in frames:
                evidence_by_capture[(frame.frame_id, frame.captured_at)] = frame
        evidence_frames = [
            EvidenceFrame.from_frame_evidence(e, relevance_score=relevance.get(e.frame_id))
            for e in evidence_by_capture.values()
        ]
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
        history_trace.frames("assembled_context", evidence_frames, pinned=pinned,
            retrieval_notes=context.retrieval_notes)
        grounded = GroundedTemplateProvider(clock=self._clock)
        record(evidence_selection_ms=(time.perf_counter()-selection_started)*1000)
        simple = re.fullmatch(r"(?:what (?:is|do you see|can you see) (?:in (?:the )?front of me|around me|here)|what objects (?:do|can) you see)[?.! ]*",
                              body.question_text.strip().lower()) or re.match(r"^(?:is|are) there\b|^do you see\b", body.question_text.strip().lower())
        intent, _ = classify_with_target(body.question_text,
            {d.label for frame in context.evidence_frames for d in frame.detections})
        selection = select_evidence(context.evidence_frames, intent=intent, now=self._clock())
        primary = selection.current[0] if selection.current else None
        sufficient = (primary is not None and primary.detection_status == "ok" and not primary.quality_issues
                      and (not primary.detections or max(d.confidence for d in primary.detections) >= .6))
        if intent == "door_state":
            from app.services.grounding.door_answer import answer_door_state
            from app.services.vision.providers import DetectionConfig, parse_class_thresholds
            config = DetectionConfig(min_confidence=self._settings.vision_detection_min_confidence,
                class_min_confidence=parse_class_thresholds(self._settings.vision_detection_class_min_confidence))
            draft = answer_door_state(context, self._clock(), self._door_assessment, config.threshold_for)
            record(answer_path="grounded_door_state", smolvlm_status="not_requested_deterministic_route")
        elif self._historical_scene_enabled(body):
            draft = self._vlm.generate_historical_scene(
                context, images=self._historical_images,
                authorize=self._authorize_historical_images,
                memory=self._memory,
            )
        elif (primary is not None and "image_blurry" in primary.quality_issues and primary.detections
              and intent in ("scene", "find", "count", "spatial", "unknown")):
            draft = grounded.generate_answer(context)
            record(answer_path="grounded_blurry_detections", smolvlm_status="not_requested_usable_detections")
        elif (self._settings.vlm_provider == "local_smol"
              and (intent != "scene" or not is_current_scene_question(body.question_text, body.language))):
            # Protected intents never reach generation, including when the
            # selective-scene opt-in is off. The shared classifier owns routing.
            draft = grounded.generate_answer(context)
            record(smolvlm_status="not_requested_deterministic_route")
        elif simple and selection.intent in ("scene", "find") and sufficient and self._settings.vlm_provider not in ("mock", "local_smol"):
            draft = grounded.generate_answer(context)
            record(smolvlm_status="not_requested_simple_detection", answer_path="grounded_detection")
        else:
            draft = generate_answer_with_degradation(
                self._vlm,
                context,
                grounded=grounded,
                fail_closed=self._settings.questions_vlm_fail_closed,
            )
        status = trace.get() or {}
        outcome = status.get("generation_outcome", "not_requested")
        if draft.used_fallback and outcome != "rejected":
            outcome = "fallback"
        source = status.get("answer_source", "template") if not draft.used_fallback else "template"
        eligibility = (status.get("smolvlm_detail") or status.get("historical_image_detail")
                       or status.get("generation_eligibility_reason") or route_reason)
        if outcome == "not_requested" and route_reason.startswith("eligible_"):
            eligibility = draft.uncertainty.reason_code or "provider_did_not_request_generation"
        record(generation_eligibility_reason=eligibility)
        if source in ("generation", "formatted_generation") and self._authorize_historical_images is not None:
            self._authorize_historical_images(body.session_id)
        record(answer_source=source, generation_outcome=outcome,
               fallback_reason=draft.uncertainty.reason_code if draft.used_fallback else None)
        history_trace.emit("answer", reason=draft.uncertainty.reason_code,
            provider=draft.provider_name, used_fallback=draft.used_fallback,
            refs=[{"frame_id": r.frame_id, "captured_at": r.captured_at} for r in draft.evidence_refs])
        if draft.evidence_refs:
            primary = next((f for f in evidence_frames if f.frame_id == draft.evidence_refs[0].frame_id
                            and f.captured_at == draft.evidence_refs[0].captured_at), None)
            if primary is not None:
                record(selected_capture_age_seconds=max(0.0, (self._clock() - primary.captured_at).total_seconds()),
                       selected_detection_status=primary.detection_status,
                       selected_ocr_status=primary.ocr_status)
                if primary.detection_status == "skipped":
                    record(selection_reason="preview_only_no_completed_detection")
        response = QuestionResponse(
            answer_id=uuid4(),
            session_id=body.session_id,
            question_text=body.question_text,
            answer_text=draft.answer_text,
            answer_source=source, generation_status=outcome,
            fallback_reason=draft.uncertainty.reason_code if draft.used_fallback else None,
            generation_eligibility_reason=eligibility,
            language=draft.language,
            uncertainty=draft.uncertainty,
            evidence_refs=draft.evidence_refs,
            created_at=utc_now(),
        )
        self._store.add_question_answer(response)
        return response

    def _generation_route_reason(self, body):
        if self._settings.vlm_provider != "local_smol":
            return "provider_not_local_smol"
        if body.language != "en":
            return "deterministic_language"
        if is_historical_scene_question(body.question_text, body.language):
            return "eligible_historical_scene" if self._settings.smol_vlm_historical_scenes_enabled else "historical_generation_disabled"
        if is_current_scene_question(body.question_text, body.language):
            return "eligible_current_scene"
        intent = classify(body.question_text)
        return "unsupported_scene_phrase" if intent == "scene" else "deterministic_" + intent

