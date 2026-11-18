"""Optional local Qwen3-VL-2B-Instruct provider (``VLM_PROVIDER=local_qwen``).

OFF by default; SmolVLM-256M (``local_smol``) stays the default image VLM.
This class reuses ``SmolVlmProvider`` unchanged for everything except model
loading and generation, so both models share exactly the same rules:

* evidence gate, answer verification and sentence formatting
  (``smol_vlm_grounding`` / ``smol_vlm_format``), safety refusals, no
  navigation/identity wording;
* the process-wide inference lock (``heavy_inference``) around loading and
  generation;
* CPU only, offline weights (``local_files_only``), bounded generation time.

Missing weights, a broken runtime or running out of memory make it abstain
with explicit high uncertainty; it never falls back to SmolVLM silently.
"""

from __future__ import annotations

import logging
from pathlib import Path
from uuid import UUID

from app.schemas.vlm import QuestionContext
from app.services.grounding.evidence import EvidenceSelection
from app.services.inference_gate import heavy_inference
from app.services.vlm.qwen_vl_runtime import (
    LoadedQwenVl,
    QwenVlCheckpointError,
    load_qwen_vl,
    run_qwen_vl_inference,
    unload_qwen_vl,
    validate_qwen_vl_checkpoint,
)
from app.services.vlm.smol_vlm_provider import SmolVlmProvider, VlmInferenceUnavailable

logger = logging.getLogger(__name__)


def validate_qwen_vl_model_path(raw: str) -> Path:
    """Require a non-empty path to an existing file or directory (no auto-download)."""
    path = raw.strip()
    if not path:
        raise ValueError("QWEN_VL_MODEL_PATH is required when VLM_PROVIDER=local_qwen")
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists():
        raise ValueError(f"QWEN_VL_MODEL_PATH does not exist: {resolved}")
    return resolved


def _is_out_of_memory(exc: BaseException) -> bool:
    if isinstance(exc, MemoryError):
        return True
    text = str(exc).lower()
    return "out of memory" in text or "not enough memory" in text or "defaultcpuallocator" in text


class QwenVlProvider(SmolVlmProvider):
    """Qwen3-VL-2B with the SmolVLM grounding, formatting and abstention rules."""

    provider_name = "local_qwen"
    quantization = "none (BF16 checkpoint loaded as float32 on CPU)"

    def __init__(self, model_path: Path, **kwargs) -> None:
        kwargs.setdefault("timeout_seconds", 60.0)
        kwargs.setdefault("max_new_tokens", 64)
        super().__init__(model_path, **kwargs)
        self._loaded_qwen: LoadedQwenVl | None = None

    def close(self) -> None:
        with self._lock:
            unload_qwen_vl(self._loaded_qwen)
            self._loaded_qwen = None

    def _ensure_runtime(self) -> None:
        if self._inferencer is not None or self._loaded_qwen is not None:
            return
        with self._lock:
            if self._loaded_qwen is not None:
                return
            try:
                directory = validate_qwen_vl_checkpoint(self._model_path)
                with heavy_inference("vlm_load"):
                    self._loaded_qwen = load_qwen_vl(directory, device=self._device)
            except QwenVlCheckpointError as exc:
                raise VlmInferenceUnavailable(str(exc)) from exc
            except (MemoryError, RuntimeError) as exc:
                if _is_out_of_memory(exc):
                    raise VlmInferenceUnavailable("out of memory while loading Qwen3-VL") from exc
                raise VlmInferenceUnavailable(f"Qwen3-VL failed to load: {type(exc).__name__}") from exc

    def _run_model_locked(
        self,
        context: QuestionContext,
        selection: EvidenceSelection,
    ) -> tuple[str, list[UUID], str]:
        if self._inferencer is not None:
            return self._inferencer(
                context, selection, model_path=self._model_path, timeout_seconds=self._timeout
            )
        assert self._loaded_qwen is not None
        frame = selection.current[0] if selection.current else selection.frames[0]
        preview = self._primary_frame_image(context.session_id, frame)
        if preview is None:
            raise VlmInferenceUnavailable("no ephemeral image preview for selected evidence frame")
        try:
            answer, level = run_qwen_vl_inference(
                self._loaded_qwen,
                rgb=preview.rgb,
                width=preview.width,
                height=preview.height,
                question=context.question_text,
                ocr_snippets=[line.text for line in frame.ocr_lines if line.text.strip()],
                detection_labels=sorted({d.label for d in frame.detections}),
                max_new_tokens=self._max_new_tokens,
                language=context.language,
                timeout_seconds=self._timeout,
            )
        except MemoryError as exc:
            raise VlmInferenceUnavailable("out of memory during Qwen3-VL generation") from exc
        except RuntimeError as exc:
            if _is_out_of_memory(exc):
                raise VlmInferenceUnavailable("out of memory during Qwen3-VL generation") from exc
            raise
        return answer, [frame.frame_id], level
