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
from datetime import datetime
from pathlib import Path
from typing import Protocol
from uuid import UUID

from app.core.datetime_utils import utc_now
from app.schemas.evidence import EvidenceRef, Uncertainty
from app.schemas.vlm import EvidenceFrame, QuestionContext, VlmAnswerDraft
from app.services.grounding.evidence import EvidenceSelection, SelectionPolicy, select_evidence
from app.services.grounding.intent import classify_with_target, parse_time_window
from app.services.inference_gate import heavy_inference
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.smol_vlm_format import format_answer
from app.services.vlm.smol_vlm_grounding import (
    DEFAULT_GATE_POLICY,
    GatePolicy,
    evidence_gate,
    verify_answer,
)
from app.services.vlm.smol_vlm_runtime import (
    LoadedSmolVlm,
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


def _unavailable_draft(
    context: QuestionContext, *, reason: str, message: str, provider_name: str = "local_smol"
) -> VlmAnswerDraft:
    return VlmAnswerDraft(
        answer_text=message,
        language=context.language,
        uncertainty=Uncertainty(level="high", reason_code=reason, message=message),
        evidence_refs=[],
        provider_name=provider_name,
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
    ) -> None:
        if not _SMOL_VLM_TIMEOUT_SECONDS_MIN <= timeout_seconds <= _SMOL_VLM_TIMEOUT_SECONDS_MAX:
            raise ValueError(
                f"timeout_seconds must be between {_SMOL_VLM_TIMEOUT_SECONDS_MIN} and "
                f"{_SMOL_VLM_TIMEOUT_SECONDS_MAX}"
            )
        if max_new_tokens < 16 or max_new_tokens > 256:
            raise ValueError("max_new_tokens must be between 16 and 256")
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
        self._templates = GroundedTemplateProvider(policy=policy, clock=clock)
        self._loaded: LoadedSmolVlm | None = None
        self._lock = threading.Lock()

    def close(self) -> None:
        with self._lock:
            unload_smol_vlm(self._loaded)
            self._loaded = None

    def _ensure_runtime(self) -> None:
        if self._inferencer is not None:
            return
        if self._loaded is not None:
            return
        with self._lock:
            if self._loaded is not None or self._inferencer is not None:
                return
            directory = validate_smol_vlm_checkpoint(resolve_checkpoint_dir(self._model_path))
            try:
                with heavy_inference("vlm_load"):
                    self._loaded = load_smol_vlm(directory, device=self._device)
            except SmolVlmCheckpointError as exc:
                raise VlmInferenceUnavailable(str(exc)) from exc

    def _primary_frame_image(self, session_id: UUID, frame: EvidenceFrame):
        if self._image_cache is None:
            return None
        return self._image_cache.get(session_id, frame.frame_id)

    def _run_model(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
    ) -> tuple[str, list[UUID], str]:
        # Task 45: one heavy local inference at a time across vision/VLM/STT.
        with heavy_inference("vlm"):
            return self._run_model_locked(context, selection)

    def _run_model_locked(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
    ) -> tuple[str, list[UUID], str]:
        if self._inferencer is not None:
            return self._inferencer(
                context,
                selection,
                model_path=self._model_path,
                timeout_seconds=self._timeout,
            )
        assert self._loaded is not None
        # The gate guarantees current evidence; answer about the newest frame.
        frame = selection.current[0] if selection.current else selection.frames[0]
        preview = self._primary_frame_image(context.session_id, frame)
        if preview is None:
            raise VlmInferenceUnavailable("no ephemeral image preview for selected evidence frame")
        ocr = [line.text for line in frame.ocr_lines if line.text.strip()]
        labels = sorted({d.label for d in frame.detections})
        answer, level = run_smol_vlm_inference(
            self._loaded,
            rgb=preview.rgb,
            width=preview.width,
            height=preview.height,
            question=context.question_text,
            ocr_snippets=ocr,
            detection_labels=labels,
            max_new_tokens=self._max_new_tokens,
            language=context.language,
            timeout_seconds=self._timeout,
        )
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

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        try:
            validate_question_text(context.question_text)
        except ValueError as exc:
            return _unavailable_draft(
                context,
                provider_name=self.provider_name,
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
        if intent == "safety":
            return _unavailable_draft(
                context,
                provider_name=self.provider_name,
                reason="safety_question",
                message=_SAFETY_MESSAGE.get(context.language, _SAFETY_MESSAGE["en"]),
            )
        if not selection.frames:
            return _unavailable_draft(
                context,
                provider_name=self.provider_name,
                reason="no_evidence",
                message="I don't have enough visual evidence to answer that question yet.",
            )
        gate = evidence_gate(selection, target=target, policy=self.gate_policy)
        if gate is not None:
            return self._template(
                context, selection, target=target, window=window,
                reason=f"evidence_gate:{gate}", used_fallback=False,
            )
        try:
            self._ensure_runtime()
            answer, cited, level = self._run_model(context, selection)
        except VlmInferenceUnavailable as exc:
            logger.warning("local_smol unavailable: %s", exc)
            return _unavailable_draft(
                context,
                provider_name=self.provider_name,
                reason="vlm_unavailable",
                message=(
                    "The local vision model is not available right now, so I cannot "
                    "interpret the image."
                ),
            )
        except TimeoutError:
            logger.warning("local_smol inference exceeded %.0f s", self._timeout)
            return _unavailable_draft(
                context,
                provider_name=self.provider_name,
                reason="inference_timeout",
                message="The local vision model took too long to answer from the image.",
            )
        except (SmolVlmCheckpointError, ValueError, RuntimeError) as exc:
            logger.warning("local_smol inference failed: %s", type(exc).__name__)
            return _unavailable_draft(
                context,
                provider_name=self.provider_name,
                reason="inference_failed",
                message="The local vision model could not answer from the image.",
            )
        if level not in ("low", "medium", "high"):
            level = "high"
        if not set(cited) <= selection.frame_ids:
            return _unavailable_draft(
                context,
                provider_name=self.provider_name,
                reason="model_rejected",
                message="The vision model returned an invalid answer.",
            )
        answer = answer.strip()
        rejected = verify_answer(
            answer, selection, target=target, language=context.language, policy=self.gate_policy,
            accept_bare_yes=self.format_answers,
        )
        if rejected is not None:
            # Never surface model text that failed verification; log only the reason.
            logger.info("local_smol answer rejected: %s", rejected)
            return self._template(
                context, selection, target=target, window=window,
                reason=f"model_rejected:{rejected}", used_fallback=True,
            )
        if not cited and level != "high":
            level = "high"
        if self.format_answers and level != "high":
            # Speak a complete sentence built from the cited evidence, not the terse model text.
            answer = format_answer(
                answer, selection, target=target, language=context.language,
                min_confidence=self.gate_policy.min_confidence,
            )
        return VlmAnswerDraft(
            answer_text=answer,
            language=context.language,
            uncertainty=Uncertainty(
                level=level,  # type: ignore[arg-type]
                reason_code="model_answer",
                message=answer,
            ),
            evidence_refs=_refs_for_frames(selection.frames, cited),
            provider_name=self.provider_name,
            used_fallback=False,
        )
