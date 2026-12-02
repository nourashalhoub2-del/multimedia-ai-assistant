"""Task 46 — retrieval plan adapts to sign/object/historical/similar intents."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.services.questions.retrieval_router import plan_question_retrieval

NOW = datetime(2026, 11, 13, 12, 0, tzinfo=timezone.utc)
VOCAB = frozenset({"chair", "door", "dog"})


@pytest.mark.parametrize(
    ("question", "run_memory", "run_semantic", "target"),
    [
        ("Is there a chair?", True, False, "chair"),
        ("How many chairs did you see?", True, False, "chair"),
        ("When did you see the dog in the last 10 minutes?", True, False, "dog"),
        ("What did you see in the last 5 minutes?", True, True, None),
        ("Did I see something similar before?", False, True, None),
        ("What changed since earlier?", False, True, None),
        ("Read the EXIT sign", False, False, None),
        ("What is in front of me?", False, False, None),
        ("What did the sign say?", False, False, None),
    ],
)
def test_retrieval_plan_flags(question: str, run_memory: bool, run_semantic: bool, target: str | None) -> None:
    plan = plan_question_retrieval(question, detection_vocabulary=VOCAB, now=NOW)
    assert plan.run_visual_memory_query is run_memory
    assert plan.run_semantic_similarity is run_semantic
    assert plan.target_label == target


def test_time_window_sets_since_on_memory_and_semantic() -> None:
    plan = plan_question_retrieval(
        "What did you see in the last 2 minutes?",
        detection_vocabulary=VOCAB,
        now=NOW,
    )
    assert plan.time_window is not None
    assert plan.semantic_since == NOW - plan.time_window
    assert plan.observation_query is not None
    assert plan.observation_query.since == plan.semantic_since


def test_find_with_time_window_applies_since_to_memory_query() -> None:
    plan = plan_question_retrieval(
        "Any chairs in the last 3 minutes?",
        detection_vocabulary=VOCAB,
        now=NOW,
    )
    assert plan.run_visual_memory_query is True
    assert plan.target_label == "chair"
    assert plan.observation_query is not None
    assert plan.observation_query.since is not None


def test_find_without_vocabulary_label_skips_memory_query() -> None:
    plan = plan_question_retrieval(
        "Is there a xyzzywidget?",
        detection_vocabulary=VOCAB,
        now=NOW,
    )
    assert plan.target_label is None
    assert plan.run_visual_memory_query is False
