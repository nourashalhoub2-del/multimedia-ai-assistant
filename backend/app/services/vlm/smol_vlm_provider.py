"""Local SmolVLM-256M-Instruct provider (Task 42, ``VLM_PROVIDER=local_smol``).

Loads Hugging Face-format weights from ``SMOL_VLM_MODEL_PATH`` only
(``local_files_only=True``). Uses ephemeral in-memory RGB previews captured at
ingest time; nothing is persisted to PostgreSQL.

The model only answers when the structured evidence (OCR / detections on the
selected frame) is clear enough, and every answer is verified against that
evidence (``smol_vlm_grounding``). Missing or weak evidence, multi-frame
questions and rejected model output are answered by the deterministic evidence
templates with explicit uncertainty. Safety questions are never answered.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID

from app.core.datetime_utils import utc_now
from app.schemas.evidence import EvidenceRef, Uncertainty
from app.schemas.vlm import EvidenceFrame, QuestionContext, VlmAnswerDraft
from app.services.grounding.evidence import EvidenceSelection, SelectionPolicy, select_evidence
from app.services.grounding.intent import classify_with_target, parse_time_window
from app.services.inference_gate import InferenceBusy, heavy_inference
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.smol_vlm_format import format_answer
from app.services.vlm.contextual_grounding import build_visual_claims, verify_contextual_description, verified_enrichment
from app.services.vlm.smol_vlm_grounding import (
    DEFAULT_GATE_POLICY,
    GatePolicy,
    evidence_gate,
    verify_answer,
)
from app.services.vlm.smol_vlm_runtime import (
    LoadedSmolVlm,
    scoped_generation_threads,
    SmolVlmCheckpointError,
    load_smol_vlm,
    resolve_checkpoint_dir,
    run_smol_vlm_inference,
    unload_smol_vlm,
    validate_smol_vlm_checkpoint,
)

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 2000
_SMOL_VLM_TIMEOUT_SECONDS_MIN = 5.0
_SMOL_VLM_TIMEOUT_SECONDS_MAX = 120.0

_SAFETY_MESSAGE = {
    "en": (
        "I can't judge whether it is safe from camera images alone. "
        "Please rely on your cane, guide dog, or someone nearby."
    ),
    "ar": (
        "لا أستطيع الحكم على ما إذا كان الوضع آمناً من صور الكاميرا وحدها. "
        "يرجى الاعتماد على عصاك أو كلبك المرشد أو شخص قريب."
    ),
}


class VlmInferenceUnavailable(RuntimeError):
    """Local weights or runtime missing; not a substitute for real inference."""
    def __init__(self, message, *, detail="model_unavailable"):
        super().__init__(message)
        self.detail = detail


class _Inferencer(Protocol):
    def __call__(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
        *,
        model_path: Path,
        timeout_seconds: float,
    ) -> tuple[str, list[UUID], str]: ...


def validate_smol_vlm_model_path(raw: str) -> Path:
    """Require a non-empty path to an existing file or directory (no auto-download)."""
    path = raw.strip()
    if not path:
        raise ValueError("SMOL_VLM_MODEL_PATH is required when VLM_PROVIDER=local_smol")
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists():
        raise ValueError(f"SMOL_VLM_MODEL_PATH does not exist: {resolved}")
    return resolved


def validate_question_text(question: str) -> str:
    text = question.strip()
    if not text:
        raise ValueError("question_text must not be empty")
    if len(text) > MAX_QUESTION_CHARS:
        raise ValueError(f"question_text exceeds {MAX_QUESTION_CHARS} characters")
    return text


def _refs_for_frames(frames: list[EvidenceFrame], cited: list[UUID]) -> list[EvidenceRef]:
    by_id = {f.frame_id: f for f in frames}
    out: list[EvidenceRef] = []
    for fid in dict.fromkeys(cited):
        frame = by_id.get(fid)
        if frame is None:
            continue
        out.append(
            EvidenceRef(
                frame_id=fid,
                captured_at=frame.captured_at,
                detection_labels=sorted({d.label for d in frame.detections}) or None,
                ocr_snippets=[line.text for line in frame.ocr_lines] or None,
            )
        )
    return out


def _unavailable_draft(context: QuestionContext, *, reason: str, message: str) -> VlmAnswerDraft:
    return VlmAnswerDraft(
        answer_text=message,
        language=context.language,
        uncertainty=Uncertainty(level="high", reason_code=reason, message=message),
        evidence_refs=[],
        provider_name="local_smol",
        used_fallback=False,
    )


class SmolVlmProvider:
    """Lazy local SmolVLM with offline Transformers loading."""

    provider_name = "local_smol"
    # The pinned checkpoint stores BF16 weights; the CPU runtime loads float32.
    quantization = "none (BF16 checkpoint loaded as float32 on CPU)"

    def __init__(
        self,
        model_path: Path,
        *,
        timeout_seconds: float = 30.0,
        max_new_tokens: int = 96,
        device: str = "cpu",
        policy: SelectionPolicy = SelectionPolicy(),
        clock: Callable[[], datetime] = utc_now,
        image_cache: EphemeralVlmFrameCache | None = None,
        inferencer: _Inferencer | None = None,
        gate_policy: GatePolicy = DEFAULT_GATE_POLICY,
        format_answers: bool = True,
        grounded_arabic: bool = False,
        gate_wait_seconds: float = 2.0,
        four_thread_scope: bool = False,
    ) -> None:
        if not _SMOL_VLM_TIMEOUT_SECONDS_MIN <= timeout_seconds <= _SMOL_VLM_TIMEOUT_SECONDS_MAX:
            raise ValueError(
                f"timeout_seconds must be between {_SMOL_VLM_TIMEOUT_SECONDS_MIN} and "
                f"{_SMOL_VLM_TIMEOUT_SECONDS_MAX}"
            )
        if max_new_tokens < 16 or max_new_tokens > 256:
            raise ValueError("max_new_tokens must be between 16 and 256")
        self._four_thread_scope = four_thread_scope
        self._model_path = model_path
        self._timeout = timeout_seconds
        self._max_new_tokens = max_new_tokens
        self._device = device
        self._policy = policy
        self._clock = clock
        self._image_cache = image_cache
        self._inferencer = inferencer
        # Public so the answer benchmark can compare policies on one loaded model.
        self.gate_policy = gate_policy
        self.format_answers = format_answers
        self._grounded_arabic = grounded_arabic
        self._templates = GroundedTemplateProvider(policy=policy, clock=clock)
        self._loaded: LoadedSmolVlm | None = None
        self._readiness = "not_loaded"
        self._load_reason = None
        self._worker_busy = False
        self._lock = threading.Lock()
        self._request_slot = threading.BoundedSemaphore(1)
        self._gate_wait = max(0.0, min(gate_wait_seconds, 2.0))

    def close(self) -> None:
        with self._lock:
            unload_smol_vlm(self._loaded)
            self._loaded = None
            self._readiness = "not_loaded"
            self._load_reason = None

    def readiness(self) -> dict:
        """Non-loading, content-free state of the actual singleton, not config."""
        return {"provider": self.provider_name,
                "state": "ready" if self._loaded is not None else self._readiness,
                "reason": self._load_reason, "worker_busy": self._worker_busy}

    def warmup(self) -> None:
        """Load once before RTC sessions start; never run generation here."""
        try:
            self._ensure_runtime()
        except (VlmInferenceUnavailable, SmolVlmCheckpointError, RuntimeError, ValueError, OSError, MemoryError, InferenceBusy) as exc:
            logger.warning("SmolVLM warmup unavailable: %s", type(exc).__name__)

    def _ensure_runtime(self) -> None:
        if self._inferencer is not None:
            return
        if self._loaded is not None:
            return
        with self._lock:
            if self._loaded is not None or self._inferencer is not None:
                return
            self._readiness, self._load_reason = "loading", None
            try:
                directory = validate_smol_vlm_checkpoint(resolve_checkpoint_dir(self._model_path))
                with heavy_inference("vlm_load", blocking=self._gate_wait > 0, timeout_seconds=self._gate_wait):
                    self._loaded = load_smol_vlm(directory, device=self._device)
                self._readiness = "ready"
            except SmolVlmCheckpointError as exc:
                self._readiness, self._load_reason = "unavailable", "model_load_failed"
                raise VlmInferenceUnavailable(str(exc), detail="model_load_failed") from exc
            except InferenceBusy:
                self._readiness, self._load_reason = "not_loaded", "model_load_gate_busy"
                raise
            except (OSError, ValueError, RuntimeError, MemoryError):
                self._readiness, self._load_reason = "unavailable", "model_load_failed"
                raise

    def _primary_frame_image(self, session_id: UUID, frame: EvidenceFrame):
        if self._image_cache is None:
            return None
        floor = self._image_cache.scene_floor(session_id)
        if floor is not None and frame.captured_at < floor:
            return None
        image = self._image_cache.get(session_id, frame.frame_id, frame.captured_at)
        if image is not None and image.evidence is not None and image.evidence.captured_at != frame.captured_at:
            return None  # reused id, but pixels belong to a different capture
        return image

    def _select_scene_pair(self, context, selection):
        """Newest reliable completed capture with its own exact RGB/evidence."""
        reason = "no_current_evidence"
        for frame in selection.current:
            if frame.quality_issues:
                reason = "evidence_gate:poor_image_quality"
                continue
            if (self._clock()-frame.captured_at).total_seconds() > self._policy.current_window.total_seconds()-7:
                reason = "insufficient_freshness_budget"
                continue
            single = replace(selection, current=[frame], historical=[],
                             detection_observed=frame.detection_status == "ok",
                             ocr_observed=frame.ocr_status == "ok")
            gate = evidence_gate(single, target=None, policy=self.gate_policy)
            if gate:
                reason = "evidence_gate:"+gate
                continue
            if self._inferencer is None:
                image = self._primary_frame_image(context.session_id, frame)
                if image is None or image.evidence is None:
                    floor = self._image_cache.scene_floor(context.session_id) if self._image_cache else None
                    other = self._image_cache.get(context.session_id, frame.frame_id) if self._image_cache else None
                    reason = ("capture_before_scene_change" if floor is not None and frame.captured_at < floor
                              else "frame_image_mismatch" if other else "frame_image_missing")
                    continue
                provenance = image.evidence.provenance
                if provenance is None or (image.width, image.height) != (provenance.processed_width, provenance.processed_height):
                    reason = "frame_image_dimensions_mismatch"
                    continue
                original = next(f for f in context.evidence_frames
                                if f.frame_id == frame.frame_id and f.captured_at == frame.captured_at)
                cached = EvidenceFrame.from_frame_evidence(image.evidence)
                if (image.evidence.session_id != context.session_id
                        or cached.model_dump(exclude={"relevance_score"}) != original.model_dump(exclude={"relevance_score"})):
                    reason = "frame_image_evidence_mismatch"
                    continue
            return single, None
        return selection, reason

    def _run_model(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
    ) -> tuple[str, list[UUID], str]:
        # Task 45: one heavy local inference at a time across vision/VLM/STT.
        with heavy_inference("vlm", blocking=self._gate_wait > 0, timeout_seconds=self._gate_wait):
            import time
            from app.services.questions.diagnostics import add_time
            started = time.perf_counter()
            try:
                with scoped_generation_threads(self._four_thread_scope):
                    return self._run_model_locked(context, selection)
            finally:
                add_time("model_generation_ms", time.perf_counter() - started)

    def _run_model_locked(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
    ) -> tuple[str, list[UUID], str]:
        age = (self._clock()-selection.current[0].captured_at).total_seconds() if selection.current else 0.0
        remaining = self._policy.current_window.total_seconds() - age
        # Reserve a six-second reasoning budget plus one second of headroom.
        # Cooperative native generation is never forcibly cancelled.
        if remaining < 7.0:
            raise VlmInferenceUnavailable("insufficient fresh evidence budget", detail="insufficient_freshness_budget")
        budget = min(self._timeout, 6.0, remaining-1.0)
        if self._inferencer is not None:
            return self._inferencer(
                context,
                selection,
                model_path=self._model_path,
                timeout_seconds=budget,
            )
        assert self._loaded is not None
        # The gate guarantees current evidence; answer about the newest frame.
        frame = selection.current[0] if selection.current else selection.frames[0]
        preview = self._primary_frame_image(context.session_id, frame)
        from app.services.questions.diagnostics import record
        record(model_image_available=preview is not None, model_frame_id=str(frame.frame_id),
               model_capture_at=frame.captured_at.isoformat())
        if preview is None:
            any_image = self._image_cache.get(context.session_id, frame.frame_id) if self._image_cache else None
            raise VlmInferenceUnavailable("no matching ephemeral image preview for selected evidence frame",
                detail="frame_image_mismatch" if any_image else "frame_image_missing")
        ocr = [line.text for line in frame.ocr_lines if line.text.strip()]
        labels = sorted({d.label for d in frame.detections})
        claims = (build_visual_claims(frame, rgb=preview.rgb, width=preview.width, height=preview.height,
                                     min_confidence=self.gate_policy.min_confidence)
                  if selection.intent == "scene" and context.language == "en" else None)
        record(generation_outcome="attempted")
        answer, level = run_smol_vlm_inference(
            self._loaded,
            rgb=preview.rgb,
            width=preview.width,
            height=preview.height,
            question=context.question_text,
            ocr_snippets=ocr,
            detection_labels=labels,
            max_new_tokens=min(self._max_new_tokens, 32),
            language=context.language,
            timeout_seconds=budget,
            visual_claims=claims.prompt_facts() if claims is not None else None,
        )
        if self._primary_frame_image(context.session_id, frame) is not preview:
            raise VlmInferenceUnavailable("selected preview invalidated during generation",
                                          detail="frame_image_invalidated")
        return answer, [frame.frame_id], level

    def _template(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
        *,
        target: str | None,
        window,
        reason: str,
        used_fallback: bool,
    ) -> VlmAnswerDraft:
        """Evidence-template answer; the reason says why the model did not answer."""
        draft = self._templates.answer_from_selection(
            context, selection, used_fallback=used_fallback, target=target, window=window
        )
        if draft.uncertainty.reason_code == "current_frame_analysis_pending":
            return draft.model_copy(update={"provider_name": self.provider_name})
        level = draft.uncertainty.level
        if level == "low":
            # The model was not trusted for this answer, so never report it as clear.
            level = "medium"
        return draft.model_copy(
            update={
                "provider_name": self.provider_name,
                "uncertainty": draft.uncertainty.model_copy(
                    update={"level": level, "reason_code": reason}
                ),
            }
        )

    def _runtime_fallback(self, context, selection, *, target, window, reason):
        # Inference/load/gate delays can outlive the original snapshot. Re-read
        # completed captures, never re-date them or borrow unrelated pixels.
        if reason == "frame_image_invalidated" and selection.current:
            invalid = {(f.frame_id, f.captured_at) for f in selection.current}
            context = context.model_copy(update={"evidence_frames": [f for f in context.evidence_frames
                if (f.frame_id, f.captured_at) not in invalid]})
        if self._image_cache is not None and selection.intent not in ("history", "similar", "change"):
            versions = {(f.frame_id, f.captured_at): f for f in context.evidence_frames}
            for frame in self._image_cache.current_evidence(context.session_id):
                versions[(frame.frame_id, frame.captured_at)] = EvidenceFrame.from_frame_evidence(frame)
            floor = self._image_cache.scene_floor(context.session_id)
            context = context.model_copy(update={"evidence_frames": [f for f in versions.values()
                if floor is None or f.captured_at >= floor]})
        selection = select_evidence(
            context.evidence_frames, intent=selection.intent, now=self._clock(),
            policy=self._policy, pinned=frozenset(context.retrieved_frame_ids), window=window,
        )
        draft = self._template(
            context, selection, target=target, window=window,
            reason=reason, used_fallback=True,
        )
        # Preserve grounded evidence when local generation fails. The reason code
        # survives the question API, which does not expose provider/used_fallback.
        message = "The local vision model did not answer; using evidence-only templates."
        answer = draft.answer_text
        if context.language == "en":
            answer = "Limited answer, the local vision model did not answer. " + answer
        return draft.model_copy(update={
            "answer_text": answer,
            "uncertainty": draft.uncertainty.model_copy(update={
                "level": draft.uncertainty.level if draft.evidence_refs and selection.intent == "scene" and context.language == "en" else "high", "message": message,
                "reason_code": "no_current_evidence" if reason == "frame_image_invalidated" and not draft.evidence_refs else reason}),
        })

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        from app.services.questions.diagnostics import record
        if not self._request_slot.acquire(blocking=False):
            intent, target = classify_with_target(context.question_text,
                {d.label for f in context.evidence_frames for d in f.detections})
            selection = select_evidence(context.evidence_frames, intent=intent, now=self._clock(), policy=self._policy)
            record(smolvlm_detail="request_in_flight")
            draft = self._runtime_fallback(context, selection, target=target, window=None, reason="inference_busy")
        else:
            self._worker_busy = True
            try:
                draft = self._generate_answer(context)
            finally:
                self._worker_busy = False
                self._request_slot.release()
        reason = draft.uncertainty.reason_code or "other"
        status = {"model_answer": "success", "inference_busy": "busy", "inference_timeout": "timeout",
                  "vlm_unavailable": "unavailable", "inference_failed": "failed"}.get(reason, reason)
        record(smolvlm_status=status)
        return draft

    def generate_historical_scene(self, context, *, images, authorize, memory):
        from app.services.vlm.historical_scene import generate_historical_scene
        return generate_historical_scene(self, context, images=images, authorize=authorize, memory=memory)

    def _generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        try:
            validate_question_text(context.question_text)
        except ValueError as exc:
            return _unavailable_draft(
                context,
                reason="invalid_question",
                message=str(exc),
            )
        now = self._clock()
        vocabulary = {d.label for f in context.evidence_frames for d in f.detections}
        intent, target = classify_with_target(context.question_text, vocabulary)
        window = parse_time_window(context.question_text) if intent == "history" else None
        selection = select_evidence(
            context.evidence_frames,
            intent=intent,
            now=now,
            policy=self._policy,
            pinned=frozenset(context.retrieved_frame_ids),
            window=window,
        )
        if selection.current and intent == "scene" and context.language == "en":
            selection, pair_reason = self._select_scene_pair(context, selection)
            if pair_reason:
                from app.services.questions.diagnostics import record
                record(smolvlm_detail=pair_reason)
                return self._runtime_fallback(context, selection, target=target, window=window,
                    reason=pair_reason if pair_reason.startswith("evidence_gate:") else "vlm_unavailable")
        elif selection.current and intent not in ("history", "change", "similar"):
            # The model sees one image. Its gate and verifier must use exactly
            # that image's detections/text, never another frame's stronger labels.
            primary = selection.current[0]
            selection = replace(
                selection, current=[primary], historical=[],
                ocr_observed=primary.ocr_status in (None, "ok"),
                detection_observed=primary.detection_status in (None, "ok"),
            )
        if context.language == "ar" and self._grounded_arabic:
            # Draft Arabic is phrased from verified structured evidence only.
            # Do not rely on this small model's unbenchmarked Arabic generation.
            return self._template(
                context, selection, target=target, window=window,
                reason="grounded_arabic_draft", used_fallback=False,
            )
        if intent == "safety":
            return _unavailable_draft(
                context,
                reason="safety_question",
                message=_SAFETY_MESSAGE.get(context.language, _SAFETY_MESSAGE["en"]),
            )
        if not selection.frames:
            if intent == "scene" and context.language == "en":
                return self._runtime_fallback(context, selection, target=target, window=window,
                                              reason="no_current_evidence")
            return _unavailable_draft(
                context,
                reason="no_evidence",
                message="I don't have enough visual evidence to answer that question yet.",
            )
        gate = evidence_gate(selection, target=target, policy=self.gate_policy)
        if gate is not None:
            if intent == "scene" and context.language == "en":
                return self._runtime_fallback(context, selection, target=target, window=window,
                                              reason=f"evidence_gate:{gate}")
            return self._template(
                context, selection, target=target, window=window,
                reason=f"evidence_gate:{gate}", used_fallback=False,
            )
        if selection.current and (self._clock()-selection.current[0].captured_at).total_seconds() > self._policy.current_window.total_seconds()-7:
            from app.services.questions.diagnostics import record
            record(smolvlm_detail="insufficient_freshness_budget")
            return self._runtime_fallback(context, selection, target=target, window=window, reason="vlm_unavailable")
        try:
            self._ensure_runtime()
            selected_preview = (self._primary_frame_image(context.session_id, selection.current[0])
                                if intent == "scene" and self._inferencer is None else None)
            answer, cited, level = self._run_model(context, selection)
        except InferenceBusy:
            from app.services.questions.diagnostics import record
            record(smolvlm_detail="inference_gate_busy")
            return self._runtime_fallback(
                context, selection, target=target, window=window, reason="inference_busy",
            )
        except VlmInferenceUnavailable as exc:
            from app.services.questions.diagnostics import record
            record(smolvlm_detail=exc.detail)
            logger.warning("local_smol unavailable: %s", exc)
            return self._runtime_fallback(
                context, selection, target=target, window=window,
                reason="frame_image_invalidated" if exc.detail == "frame_image_invalidated" else "vlm_unavailable",
            )
        except TimeoutError:
            logger.warning("local_smol inference exceeded %.0f s", min(self._timeout, 6.0))
            return self._runtime_fallback(
                context, selection, target=target, window=window, reason="inference_timeout",
            )
        except MemoryError:
            from app.services.questions.diagnostics import record
            record(smolvlm_detail="memory_pressure")
            return self._runtime_fallback(context, selection, target=target, window=window, reason="memory_pressure")
        except (SmolVlmCheckpointError, ValueError, RuntimeError, OSError) as exc:
            from app.services.questions.diagnostics import record
            record(smolvlm_detail=("model_load_failed" if self._readiness == "unavailable" else
                                  "invalid_model_input" if isinstance(exc, ValueError) else "model_runtime_error"),
                   smolvlm_exception_type=type(exc).__name__)
            logger.warning("local_smol inference failed: %s", type(exc).__name__)
            return self._runtime_fallback(
                context, selection, target=target, window=window, reason="inference_failed",
            )
        if level not in ("low", "medium", "high"):
            level = "high"
        if selection.current and (self._clock() - selection.current[0].captured_at) > self._policy.current_window:
            # Generation can outlast capture freshness too. Never return its
            # now-stale claims as a description of the current view.
            from app.services.questions.diagnostics import record
            record(smolvlm_detail="capture_expired_during_generation")
            draft = self._runtime_fallback(context, selection, target=target, window=window,
                                           reason="capture_expired_during_generation")
            if not draft.evidence_refs:
                draft = draft.model_copy(update={"uncertainty": draft.uncertainty.model_copy(
                    update={"reason_code": "no_current_evidence"})})
            return draft
        if not set(cited) <= selection.frame_ids:
            return _unavailable_draft(
                context,
                reason="model_rejected",
                message="The vision model returned an invalid answer.",
            )
        answer = answer.strip()
        rejected = verify_answer(
            answer, selection, target=target, language=context.language, policy=self.gate_policy,
            accept_bare_yes=self.format_answers,
        )
        contextual = intent == "scene" and context.language == "en"
        partial = None
        if contextual:
            frame = selection.current[0]
            image = self._primary_frame_image(context.session_id, frame)
            claims = build_visual_claims(frame, rgb=image.rgb if image else None,
                width=image.width if image else 0, height=image.height if image else 0,
                min_confidence=self.gate_policy.min_confidence)
            rejected = verify_contextual_description(answer, selection, self.gate_policy, claims)
            if level == "high" or not cited:
                rejected = rejected or "model_uncertain"
            elif rejected:
                partial = verified_enrichment(answer, selection, self.gate_policy, claims)
        if rejected is not None and partial is None:
            # Never surface model text that failed verification; log only the reason.
            logger.info("local_smol answer rejected: %s", rejected)
            from app.services.questions.diagnostics import record
            record(generation_outcome="rejected", generation_rejection=rejected, answer_source="template")
            return self._runtime_fallback(context, selection, target=target, window=window,
                                          reason=f"model_rejected:{rejected}")
        if not cited and level != "high":
            level = "high"
        if contextual and self._clock()-selection.current[0].captured_at > self._policy.current_window:
            return self._runtime_fallback(context, selection, target=target, window=window,
                                          reason="capture_expired_during_generation")
        if contextual and self._inferencer is None and self._primary_frame_image(context.session_id, selection.current[0]) is not selected_preview:
            from app.services.questions.diagnostics import record
            record(smolvlm_detail="frame_image_invalidated")
            return self._runtime_fallback(context, selection, target=target, window=window,
                                          reason="frame_image_invalidated")
        if partial:
            baseline = self._templates.answer_from_selection(
                context, selection, used_fallback=False, target=target, window=window)
            answer = baseline.answer_text + " " + partial
            level = "medium"
        if self.format_answers and level != "high" and not contextual:
            # Speak a complete sentence built from the cited evidence, not the terse model text.
            answer = format_answer(
                answer, selection, target=target, language=context.language,
                min_confidence=self.gate_policy.min_confidence,
            )
        from app.services.questions.diagnostics import record
        record(generation_outcome="partial_verified" if partial else "accepted", answer_source=(
            "verified_enrichment" if partial else
            "formatted_generation" if self.format_answers and level != "high" and not contextual else "generation"))
        if partial:
            record(generation_rejection=rejected)
        return VlmAnswerDraft(
            answer_text=answer,
            language=context.language,
            uncertainty=Uncertainty(
                level=level,  # type: ignore[arg-type]
                reason_code="verified_enrichment" if partial else "model_answer",
                message=answer,
            ),
            evidence_refs=_refs_for_frames(selection.frames, cited),
            provider_name=self.provider_name,
            used_fallback=False,
        )
