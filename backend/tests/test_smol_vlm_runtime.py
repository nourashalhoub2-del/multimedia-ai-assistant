"""SmolVLM runtime: offline validation and image forwarding (not real weights)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.services.vlm.smol_vlm_runtime import (
    LoadedSmolVlm,
    SmolVlmCheckpointError,
    load_smol_vlm,
    run_smol_vlm_inference,
    validate_smol_vlm_checkpoint,
)


def _require_transformers_auto() -> tuple[type, type]:
    """Skip when optional `transformers` stack is missing or ABI-broken (numpy/sklearn)."""
    pytest.importorskip("transformers")
    try:
        from transformers import AutoModelForVision2Seq, AutoProcessor

        return AutoProcessor, AutoModelForVision2Seq
    except ValueError as exc:
        pytest.skip(f"transformers unusable in this environment: {exc}")


def _checkpoint(tmp_path: Path) -> Path:
    directory = tmp_path / "smol"
    directory.mkdir()
    (directory / "config.json").write_text(json.dumps({"model_type": "smolvlm"}), encoding="utf-8")
    (directory / "model.safetensors").write_bytes(b"not-real-weights")
    (directory / "tokenizer_config.json").write_text("{}", encoding="utf-8")
    return directory


def test_validate_checkpoint_requires_config_and_weights(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SmolVlmCheckpointError, match="config.json"):
        validate_smol_vlm_checkpoint(empty)
    directory = _checkpoint(tmp_path)
    assert validate_smol_vlm_checkpoint(directory) == directory.resolve()


def test_load_uses_local_files_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    auto_processor, auto_model = _require_transformers_auto()
    directory = _checkpoint(tmp_path)
    captured: dict = {}

    class _Model:
        device = "cpu"

        def eval(self):
            return self

        def to(self, device):
            return self

    def fake_processor(*args, **kwargs):
        captured["processor_kwargs"] = kwargs
        assert kwargs.get("local_files_only") is True
        return MagicMock()

    def fake_model(*args, **kwargs):
        captured["model_kwargs"] = kwargs
        assert kwargs.get("local_files_only") is True
        return _Model()

    monkeypatch.setattr(auto_processor, "from_pretrained", fake_processor)
    monkeypatch.setattr(auto_model, "from_pretrained", fake_model)
    loaded = load_smol_vlm(directory)
    assert isinstance(loaded, LoadedSmolVlm)


def test_hub_download_not_called(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    auto_processor, auto_model = _require_transformers_auto()
    directory = _checkpoint(tmp_path)

    def forbidden(*_a, **_k):
        raise AssertionError("Hugging Face Hub download must not be called")

    hub = pytest.importorskip("huggingface_hub")
    monkeypatch.setattr(hub, "hf_hub_download", forbidden)
    monkeypatch.setattr(auto_processor, "from_pretrained", lambda *a, **k: MagicMock())
    monkeypatch.setattr(
        auto_model,
        "from_pretrained",
        lambda *a, **k: type("M", (), {"eval": lambda s: s, "to": lambda s, d: s})(),
    )
    load_smol_vlm(directory)


def test_inference_passes_pil_image_to_processor(tmp_path: Path) -> None:
    pytest.importorskip("torch", reason="torch is optional (VLM_PROVIDER=local_smol only)")
    seen: dict = {}

    class _Processor:
        def __call__(self, **kwargs):
            seen.update(kwargs)
            return {"input_ids": __import__("torch").tensor([[0]])}

        def decode(self, *_a, **_k):
            return "I see a sign."

    class _Model:
        device = "cpu"

        def generate(self, **_k):
            import torch

            return torch.tensor([[1, 2]])

    loaded = LoadedSmolVlm(processor=_Processor(), model=_Model(), checkpoint_dir=tmp_path)
    rgb = b"\xff\x00\x00" * (4 * 4)
    answer, level = run_smol_vlm_inference(
        loaded,
        rgb=rgb,
        width=4,
        height=4,
        question="What color?",
        ocr_snippets=[],
        detection_labels=[],
        max_new_tokens=16,
    )
    assert seen.get("images") is not None
    assert answer
    assert level in ("low", "medium", "high")
