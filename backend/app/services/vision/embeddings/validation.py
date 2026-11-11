"""Validate embedding vectors before persistence (no fake or zero vectors)."""

from __future__ import annotations

import math


class InvalidEmbeddingVector(ValueError):
    """Embedding failed validation and must not be stored."""


def validate_embedding_vector(values: list[float], *, dimensions: int) -> list[float]:
    """Return ``values`` when dimension, finiteness and L2 norm checks pass."""
    if dimensions < 1:
        raise InvalidEmbeddingVector("dimensions must be positive")
    if len(values) != dimensions:
        raise InvalidEmbeddingVector(f"expected {dimensions}-d vector, got {len(values)}")
    norm_sq = 0.0
    out: list[float] = []
    for raw in values:
        if not math.isfinite(raw):
            raise InvalidEmbeddingVector("embedding contains non-finite values")
        v = float(raw)
        out.append(v)
        norm_sq += v * v
    if norm_sq <= 1e-20:
        raise InvalidEmbeddingVector("embedding has zero norm")
    return out


def format_pgvector(values: list[float]) -> str:
    """pgvector text input for psycopg ``%s::vector`` casts."""
    validate_embedding_vector(values, dimensions=len(values))
    return "[" + ",".join(repr(v) for v in values) + "]"
