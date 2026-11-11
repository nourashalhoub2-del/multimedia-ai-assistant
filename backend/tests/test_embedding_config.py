"""Embedding provider configuration (OpenCLIP path only; no downloads)."""

from __future__ import annotations

from pathlib import Path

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
