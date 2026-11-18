"""Transformers runtime for Qwen3-VL-2B-Instruct (offline local path only, CPU).

Optional second VLM (``VLM_PROVIDER=local_qwen``); SmolVLM stays the default
image VLM. The prompt is the same one SmolVLM gets (``smol_vlm_runtime``) so
the two models are compared on identical inputs.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

from app.services.vlm.smol_vlm_runtime import _UNCERTAIN, _build_user_text

logger = logging.getLogger(__name__)

# One image at most 512x512 px: Qwen3-VL uses 32x32 px per visual token
# (patch 16, merge 2), so ~256 image tokens. The checkpoint default
# (16.7 MP) is far too slow on the CPU laptop profile.
MAX_IMAGE_PIXELS = 512 * 512
MIN_IMAGE_PIXELS = 64 * 64


class QwenVlCheckpointError(ValueError):
    """Local checkpoint is missing required files or the runtime is unavailable."""


@dataclass
class LoadedQwenVl:
    processor: object
    model: object
    checkpoint_dir: Path


def validate_qwen_vl_checkpoint(path: Path) -> Path:
    """Require ``config.json`` (qwen3_vl) and weights; never contact the Hub."""
    directory = path.expanduser().resolve()
    if directory.is_file():
        directory = directory.parent
    if not directory.is_dir():
        raise QwenVlCheckpointError(f"path does not exist: {directory}")
    config = directory / "config.json"
    if not config.is_file():
        raise QwenVlCheckpointError(f"missing config.json under {directory}")
    try:
        meta = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise QwenVlCheckpointError("config.json is unreadable or invalid JSON") from exc
    model_type = str(meta.get("model_type", "")).lower()
    if model_type and "qwen" not in model_type:
        raise QwenVlCheckpointError(f"config.json model_type {model_type!r} is not a Qwen VL model")
    if not (directory / "model.safetensors").is_file() and not (
        directory / "model.safetensors.index.json"
    ).is_file():
        raise QwenVlCheckpointError(f"missing model.safetensors under {directory}")
    return directory


def load_qwen_vl(checkpoint_dir: Path, *, device: str = "cpu") -> LoadedQwenVl:
    directory = validate_qwen_vl_checkpoint(checkpoint_dir)
    if device != "cpu":
        raise QwenVlCheckpointError("only CPU device is supported on the laptop profile")
    try:
        import torch
        from transformers import AutoProcessor

        try:
            from transformers import Qwen3VLForConditionalGeneration as model_cls
        except ImportError:  # pragma: no cover - older transformers
            from transformers import AutoModelForImageTextToText as model_cls
    except ImportError as exc:
        raise QwenVlCheckpointError(
            "Qwen3-VL requires optional packages `torch` and `transformers>=4.57` "
            "(see docs/qwen3-vl-model-setup.md)."
        ) from exc
    try:
        processor = AutoProcessor.from_pretrained(directory, local_files_only=True)
        model = model_cls.from_pretrained(
            directory,
            local_files_only=True,
            dtype=torch.float32,
            low_cpu_mem_usage=True,
        )
    except OSError as exc:
        raise QwenVlCheckpointError(f"failed to load local checkpoint: {exc}") from exc
    image_processor = getattr(processor, "image_processor", None)
    if image_processor is not None:
        image_processor.size = {"longest_edge": MAX_IMAGE_PIXELS, "shortest_edge": MIN_IMAGE_PIXELS}
    model.eval()
    model.to(device)
    logger.info("Qwen3-VL loaded from %s (device=%s)", directory.name, device)
    return LoadedQwenVl(processor=processor, model=model, checkpoint_dir=directory)


def run_qwen_vl_inference(
    loaded: LoadedQwenVl,
    *,
    rgb: bytes,
    width: int,
    height: int,
    question: str,
    ocr_snippets: list[str],
    detection_labels: list[str],
    max_new_tokens: int,
    language: str = "en",
    timeout_seconds: float = 60.0,
) -> tuple[str, str]:
    """Return ``(answer_text, uncertainty_level)`` for one image (same contract as SmolVLM)."""
    try:
        import torch
        from PIL import Image
    except ImportError as exc:
        raise QwenVlCheckpointError("Pillow and torch are required for Qwen3-VL inference") from exc
    if len(rgb) != width * height * 3:
        raise ValueError("rgb length does not match width*height*3")
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    image = Image.frombytes("RGB", (width, height), rgb)
    user_text = _build_user_text(
        question, ocr_snippets=ocr_snippets, labels=detection_labels, language=language
    )
    messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": user_text}]}]
    processor, model = loaded.processor, loaded.model
    prompt = processor.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
    inputs = processor(text=[prompt], images=[image], return_tensors="pt")
    inputs = {k: v.to(model.device) if hasattr(v, "to") else v for k, v in inputs.items()}
    deadline = time.monotonic() + timeout_seconds

    class _Deadline:
        expired = False

        def __call__(self, *_args, **_kwargs) -> bool:
            if time.monotonic() >= deadline:
                self.expired = True
            return self.expired

    stop = _Deadline()
    with torch.inference_mode():
        output_ids = model.generate(
            **inputs, max_new_tokens=max_new_tokens, do_sample=False, stopping_criteria=[stop]
        )
    if stop.expired or time.monotonic() >= deadline:
        raise TimeoutError("Qwen3-VL generation exceeded timeout_seconds")
    input_length = int(inputs["input_ids"].shape[-1])
    generated = output_ids[0][input_length:]
    decode = getattr(processor, "decode", None) or processor.tokenizer.decode
    text = decode(generated, skip_special_tokens=True).strip()
    text = re.sub(r"^\s*assistant\s*:\s*", "", text, flags=re.IGNORECASE)
    if not text:
        return "I'm not sure. I could not interpret the image evidence.", "high"
    level = "high" if _UNCERTAIN.search(text) else "medium"
    return text[:600], level


def unload_qwen_vl(loaded: LoadedQwenVl | None) -> None:
    if loaded is None:
        return
    try:
        import gc

        del loaded.model
        del loaded.processor
        gc.collect()
    except Exception:  # noqa: BLE001
        logger.debug("qwen_vl unload failed", exc_info=True)
