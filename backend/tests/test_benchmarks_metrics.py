"""Metric math for the Task 63/64 benchmark harness."""

from __future__ import annotations

import pytest

from benchmarks.metrics import mean_reciprocal_rank, percentile, recall_at_k, summarize_latencies


def test_percentile_linear_interpolation_matches_hand_computation() -> None:
    values = [10, 20, 30, 40]
    assert percentile(values, 0) == 10
    assert percentile(values, 100) == 40
    assert percentile(values, 50) == 25  # rank 1.5 -> halfway between 20 and 30
    assert percentile(values, 95) == pytest.approx(38.5)  # rank 2.85 -> 30 + 0.85 * 10


def test_percentile_is_order_independent_and_handles_single_value() -> None:
    assert percentile([40, 10, 30, 20], 50) == 25
    assert percentile([7.5], 95) == 7.5


@pytest.mark.parametrize("bad", [[], [1.0, float("nan")], [float("inf")]])
def test_percentile_rejects_empty_or_non_finite(bad) -> None:
    with pytest.raises(ValueError):
        percentile(bad, 50)


@pytest.mark.parametrize("q", [-1, 100.1])
def test_percentile_rejects_out_of_range_q(q) -> None:
    with pytest.raises(ValueError):
        percentile([1, 2, 3], q)


def test_summarize_latencies() -> None:
    s = summarize_latencies([1.0, 2.0, 3.0, 4.0, 100.0])
    assert s["n"] == 5
    assert s["p50_ms"] == 3.0
    assert s["p95_ms"] == pytest.approx(80.8)  # rank 3.8 -> 4 + 0.8 * 96
    assert s["mean_ms"] == 22.0
    assert (s["min_ms"], s["max_ms"]) == (1.0, 100.0)
    with pytest.raises(ValueError):
        summarize_latencies([])


def test_recall_at_k_counts_queries_with_a_hit_in_top_k() -> None:
    rankings = [["a", "b", "c"], ["x", "a", "b"], ["x", "y", "z"]]
    relevant = [{"a"}, {"a"}, {"a"}]
    assert recall_at_k(rankings, relevant, 1) == pytest.approx(1 / 3)
    assert recall_at_k(rankings, relevant, 2) == pytest.approx(2 / 3)
    assert recall_at_k(rankings, relevant, 5) == pytest.approx(2 / 3)


def test_recall_at_k_accepts_any_of_several_relevant_items() -> None:
    assert recall_at_k([["b", "a"]], [{"a", "b"}], 1) == 1.0


def test_recall_at_k_short_ranking_is_a_miss_not_an_error() -> None:
    assert recall_at_k([[]], [{"a"}], 5) == 0.0


def test_mean_reciprocal_rank() -> None:
    rankings = [["a", "b"], ["b", "a"], ["b", "c"]]
    relevant = [{"a"}, {"a"}, {"a"}]
    assert mean_reciprocal_rank(rankings, relevant) == pytest.approx((1 + 0.5 + 0) / 3)


@pytest.mark.parametrize(
    "rankings, relevant, k",
    [
        ([["a"]], [{"a"}, {"b"}], 1),  # length mismatch
        ([], [], 1),  # no queries
        ([["a"]], [set()], 1),  # no relevant item
        ([["a"]], [{"a"}], 0),  # bad k
    ],
)
def test_recall_at_k_rejects_invalid_input(rankings, relevant, k) -> None:
    with pytest.raises(ValueError):
        recall_at_k(rankings, relevant, k)
