"""Cosine similarity helpers for CLIP embeddings (Task 41).

Vectors are expected L2-normalised as produced by the embedding provider.
``FRAME_EMBEDDING_DUPLICATE_MAX_DISTANCE`` (default 0.06) is the maximum
cosine distance treated as a near-duplicate during ingestion — roughly
corresponding to >0.94 cosine similarity for unit vectors.
"""

from __future__ import annotations

# Documented default; ingestion passes Settings.frame_embedding_duplicate_max_distance.
DEFAULT_NEAR_DUPLICATE_MAX_DISTANCE = 0.06

# Documented with synthetic vectors in docs/vision-embedding-similarity-threshold.md
# and backend/tests/test_embedding_near_duplicate.py (not real OpenCLIP).


def cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na <= 0 or nb <= 0:
        raise ValueError("zero-norm vector in similarity search")
    return 1.0 - dot / (na * nb)


def is_near_duplicate(
    a: list[float],
    b: list[float],
    *,
    max_distance: float = DEFAULT_NEAR_DUPLICATE_MAX_DISTANCE,
) -> bool:
    if max_distance < 0:
        raise ValueError("max_distance must be non-negative")
    return cosine_distance(a, b) <= max_distance
