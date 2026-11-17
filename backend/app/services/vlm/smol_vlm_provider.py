"""Local SmolVLM-256M-Instruct provider (Task 42, ``VLM_PROVIDER=local_smol``).

Loads Hugging Face-format weights from ``SMOL_VLM_MODEL_PATH`` only
(``local_files_only=True``). Uses ephemeral in-memory RGB previews captured at
ingest time; nothing is persisted to PostgreSQL.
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
from app.services.grounding.intent import classify
from app.services.inference_gate import heavy_inference
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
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
        frame = selection.frames[0]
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
        )
        return answer, [frame.frame_id], level

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        try:
            validate_question_text(context.question_text)
        except ValueError as exc:
            return _unavailable_draft(
                context,
                reason="invalid_question",
                message=str(exc),
            )
        now = self._clock()
        intent = classify(context.question_text)
        selection = select_evidence(
            context.evidence_frames,
            intent=intent,
            now=now,
            policy=self._policy,
        )
        if intent == "safety":
            return _unavailable_draft(
                context,
                reason="safety_question",
                message=(
                    "I can't judge whether it is safe from camera images alone. "
                    "Please rely on your cane, guide dog, or someone nearby."
                ),
            )
        if not selection.frames:
            return _unavailable_draft(
                context,
                reason="no_evidence",
                message="I don't have enough visual evidence to answer that question yet.",
            )
        try:
            self._ensure_runtime()
            answer, cited, level = self._run_model(context, selection)
        except VlmInferenceUnavailable as exc:
            logger.warning("local_smol unavailable: %s", exc)
            return _unavailable_draft(
                context,
                reason="vlm_unavailable",
                message=(
                    "The local vision model is not available right now, so I cannot "
                    "interpret the image."
                ),
            )
        except (SmolVlmCheckpointError, ValueError, RuntimeError) as exc:
            logger.warning("local_smol inference failed: %s", type(exc).__name__)
            return _unavailable_draft(
                context,
                reason="inference_failed",
                message="The local vision model could not answer from the image.",
            )
        if level not in ("low", "medium", "high"):
            level = "high"
        if not set(cited) <= selection.frame_ids:
            return _unavailable_draft(
                context,
                reason="model_rejected",
                message="The vision model returned an invalid answer.",
            )
        if not cited and level != "high":
            level = "high"
        return VlmAnswerDraft(
            answer_text=answer.strip(),
            language=context.language,
            uncertainty=Uncertainty(
                level=level,  # type: ignore[arg-type]
                reason_code="model_answer",
                message=answer.strip(),
            ),
            evidence_refs=_refs_for_frames(selection.frames, cited),
            provider_name=self.provider_name,
            used_fallback=False,
        )
