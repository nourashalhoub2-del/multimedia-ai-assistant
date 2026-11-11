"""Embedding vector validation rules."""

from __future__ import annotations

import math

import pytest

from app.services.vision.embeddings.validation import (
    InvalidEmbeddingVector,
    format_pgvector,
    validate_embedding_vector,
)


def _unit_vector(dim: int = 512, index: int = 0) -> list[float]:
    v = [0.0] * dim
    v[index] = 1.0
    return v


def test_accepts_finite_nonzero_vector() -> None:
    v = _unit_vector()
    assert validate_embedding_vector(v, dimensions=512) == v


def test_rejects_wrong_dimension() -> None:
    with pytest.raises(InvalidEmbeddingVector, match="expected 512"):
        validate_embedding_vector([1.0, 0.0], dimensions=512)


def test_rejects_non_finite() -> None:
    bad = _unit_vector()
    bad[10] = math.inf
    with pytest.raises(InvalidEmbeddingVector, match="non-finite"):
        validate_embedding_vector(bad, dimensions=512)


def test_rejects_zero_norm() -> None:
    with pytest.raises(InvalidEmbeddingVector, match="zero norm"):
        validate_embedding_vector([0.0] * 512, dimensions=512)


def test_format_pgvector_produces_bracketed_list() -> None:
    text = format_pgvector(_unit_vector())
    assert text.startswith("[") and text.endswith("]")
