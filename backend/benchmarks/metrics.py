"""Pure metric helpers: latency percentiles and retrieval ranking metrics."""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence


def percentile(values: Sequence[float], q: float) -> float:
    """Percentile with linear interpolation between closest ranks.

    Same definition as ``numpy.percentile(..., method="linear")``: the value at
    fractional rank ``(n - 1) * q / 100`` of the sorted sample.
    """
    if not values:
        raise ValueError("percentile of an empty sample")
    if not 0.0 <= q <= 100.0:
        raise ValueError("q must be within [0, 100]")
    ordered = sorted(float(v) for v in values)
    if any(not math.isfinite(v) for v in ordered):
        raise ValueError("sample contains non-finite values")
    rank = (len(ordered) - 1) * q / 100.0
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)


def summarize_latencies(samples_ms: Sequence[float]) -> dict[str, float | int]:
    """n, p50, p95, mean, min, max (milliseconds, rounded to 0.01)."""
    if not samples_ms:
        raise ValueError("no latency samples")
    return {
        "n": len(samples_ms),
        "p50_ms": round(percentile(samples_ms, 50), 2),
        "p95_ms": round(percentile(samples_ms, 95), 2),
        "mean_ms": round(sum(samples_ms) / len(samples_ms), 2),
        "min_ms": round(min(samples_ms), 2),
        "max_ms": round(max(samples_ms), 2),
    }


def _check_lengths(rankings: Sequence[Sequence[Hashable]], relevant: Sequence[set]) -> None:
    if len(rankings) != len(relevant):
        raise ValueError("rankings and relevant sets must have the same length")
    if not rankings:
        raise ValueError("no queries")
    if any(not rel for rel in relevant):
        raise ValueError("every query needs at least one relevant item")


def recall_at_k(
    rankings: Sequence[Sequence[Hashable]],
    relevant: Sequence[set],
    k: int,
) -> float:
    """Fraction of queries with at least one relevant item in the top ``k``.

    This is the "hit rate" form of recall@k used when each query has one (or a
    few interchangeable) correct answers.
    """
    if k < 1:
        raise ValueError("k must be >= 1")
    _check_lengths(rankings, relevant)
    hits = sum(1 for ranked, rel in zip(rankings, relevant) if any(r in rel for r in ranked[:k]))
    return hits / len(rankings)


def mean_reciprocal_rank(
    rankings: Sequence[Sequence[Hashable]],
    relevant: Sequence[set],
) -> float:
    """Mean of 1/rank of the first relevant item (0 when none is retrieved)."""
    _check_lengths(rankings, relevant)
    total = 0.0
    for ranked, rel in zip(rankings, relevant):
        for i, item in enumerate(ranked, start=1):
            if item in rel:
                total += 1.0 / i
                break
    return total / len(rankings)
