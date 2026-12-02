"""Embedding provider configuration (OpenCLIP path only; no downloads)."""

from __future__ import annotations

from pathlib import Path
import sys
import types

import pytest

from app.config import Settings
from app.services.vision.embeddings import (
    EmbeddingUnavailable,
    create_embedding_provider,
    validate_embedding_config,
)


def test_none_provider_has_no_problems() -> None:
    settings = Settings(_env_file=None, EMBEDDING_PROVIDER="none")
    assert validate_embedding_config(settings) == []
    assert create_embedding_provider(settings) is None


def test_openclip_requires_absolute_existing_path(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        EMBEDDING_PROVIDER="openclip",
        EMBEDDING_MODEL_PATH=str((tmp_path / "missing.pt").resolve()),
    )
    problems = validate_embedding_config(settings)
    assert any("does not exist" in p for p in problems)
    with pytest.raises(EmbeddingUnavailable):
        create_embedding_provider(settings)


def test_openclip_wrong_dimensions_rejected(tmp_path: Path) -> None:
    weights = tmp_path / "weights.pt"
    weights.write_bytes(b"not-a-real-checkpoint")
    settings = Settings(
        _env_file=None,
        EMBEDDING_PROVIDER="openclip",
        EMBEDDING_MODEL_PATH=str(weights.resolve()),
        EMBEDDING_DIMENSIONS=256,
    )
    problems = validate_embedding_config(settings)
    assert any("512" in p for p in problems)


def test_openclip_uses_checkpoint_loader_for_torchscript_archive(monkeypatch, tmp_path: Path) -> None:
    """Official OpenAI .pt files are TorchScript archives, not plain state dicts."""
    checkpoint = tmp_path / "ViT-B-32.pt"
    checkpoint.write_bytes(b"fake-torchscript-archive")
    loaded = {}

    class Model:
        def eval(self):
            loaded["eval"] = True

    fake_open_clip = types.ModuleType("open_clip")
    fake_open_clip.create_model_and_transforms = lambda *a, **kw: (Model(), None, "preprocess")
    fake_open_clip.load_checkpoint = lambda model, path: loaded.update(model=model, path=path)
    fake_torch = types.ModuleType("torch")
    monkeypatch.setitem(sys.modules, "open_clip", fake_open_clip)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider

    provider = OpenClipEmbeddingProvider(str(checkpoint.resolve()))
    provider._ensure_loaded()
    assert loaded["path"] == str(checkpoint.resolve())
    assert loaded["eval"] is True


def test_openclip_falls_back_to_jit_for_weights_only_torchscript_error(monkeypatch, tmp_path: Path) -> None:
    checkpoint = tmp_path / "ViT-B-32.pt"
    checkpoint.write_bytes(b"fake-torchscript-archive")
    loaded = {}

    class Model:
        def load_state_dict(self, state):
            loaded["state"] = state

        def eval(self):
            loaded["eval"] = True

    class Scripted:
        def state_dict(self):
            return {"visual.weight": "fake", "input_resolution": 224}

    fake_open_clip = types.ModuleType("open_clip")
    fake_open_clip.create_model_and_transforms = lambda *a, **kw: (Model(), None, "preprocess")

    def reject(_model, _path):
        raise RuntimeError("Cannot use weights_only=True with TorchScript archives")

    fake_open_clip.load_checkpoint = reject
    fake_torch = types.ModuleType("torch")
    fake_torch.jit = types.SimpleNamespace(
        load=lambda path, map_location: loaded.update(jit_path=path, device=map_location) or Scripted()
    )
    monkeypatch.setitem(sys.modules, "open_clip", fake_open_clip)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider

    provider = OpenClipEmbeddingProvider(str(checkpoint.resolve()), device="cpu")
    provider._ensure_loaded()
    assert loaded["jit_path"] == str(checkpoint.resolve())
    assert loaded["device"] == "cpu"
    assert loaded["state"] == {"visual.weight": "fake"}
    assert loaded["eval"] is True
