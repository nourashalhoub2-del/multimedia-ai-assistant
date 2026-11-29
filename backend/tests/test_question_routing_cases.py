"""Task 46 — routing cases in English and Arabic (OCR, object, history, similarity, safety).

Checks both the base intent and the retrieval plan that the question service
derives from it (memory query / semantic leg / target label / time window).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.services.grounding.intent import classify, parse_time_window
from app.services.questions.retrieval_router import plan_question_retrieval

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)
VOCAB = frozenset({"chair", "door", "dog", "bus", "bicycle", "laptop", "cup"})


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        # OCR / "what does it say"
        ("What does it say?", "read_text"),
        ("What does the sign say?", "read_text"),
        ("Read the label for me", "read_text"),
        ("Is there any text here?", "text_presence"),
        ("اقرأ اللافتة", "read_text"),
        ("ماذا مكتوب هنا؟", "read_text"),
        ("هل يوجد نص؟", "text_presence"),
        # Objects / "what is in front"
        ("What is in front of me?", "scene"),
        ("What can you see?", "scene"),
        ("Describe what is around me", "scene"),
        ("ماذا يوجد أمامي؟", "scene"),
        ("ماذا ترى؟", "scene"),
        # History / "what did I pass"
        ("What did I pass?", "history"),
        ("Did I pass a bus?", "history"),
        ("Have I seen a dog?", "history"),
        ("Was there a laptop?", "history"),
        ("What did you see earlier?", "history"),
        ("هل مررت بحافلة؟", "history"),
        ("ماذا رأيت سابقاً؟", "history"),
        ("متى رأيت الكلب؟", "history"),
        # Similarity
        ("Did I see something similar before?", "similar"),
        ("Does this look like the place from before?", "similar"),
        ("هل رأيت شيئًا مشابهًا؟", "similar"),
        # Change
        ("What changed?", "change"),
        ("ماذا تغير؟", "change"),
        # Safety is always its own intent (never answered affirmatively)
        ("Is it safe to cross the street?", "safety"),
        ("Can I walk forward?", "safety"),
        ("هل الطريق آمن؟", "safety"),
    ],
)
def test_classify_intent(question: str, intent: str) -> None:
    assert classify(question) == intent


@pytest.mark.parametrize(
    ("question", "routed", "target", "run_memory", "run_semantic"),
    [
        ("Is there a chair?", "find", "chair", True, False),
        ("Where is the door?", "find", "door", True, False),
        ("How many chairs do you see?", "count", "chair", True, False),
        ("هل يوجد كرسي؟", "find", "chair", True, False),
        ("Did I pass a bicycle in the last 10 minutes?", "history", "bicycle", True, False),
        ("Was there a laptop in the last hour?", "history", "laptop", True, False),
        ("هل مررت بحافلة خلال 5 دقائق؟", "history", "bus", True, False),
        ("What did I pass in the last 5 minutes?", "history", None, True, True),
        ("Did I see something similar before?", "similar", None, False, True),
        ("What does the sign say?", "read_text", None, False, False),
        ("What is in front of me?", "scene", None, False, False),
        ("Is it safe to cross?", "safety", None, False, False),
    ],
)
def test_retrieval_plan(question, routed, target, run_memory, run_semantic) -> None:
    plan = plan_question_retrieval(question, detection_vocabulary=VOCAB, now=NOW)
    assert plan.routed_intent == routed
    assert plan.target_label == target
    assert plan.run_visual_memory_query is run_memory
    assert plan.run_semantic_similarity is run_semantic
    if run_memory:
        assert plan.observation_query is not None
        assert plan.observation_query.labels == ((target,) if target else ())


@pytest.mark.parametrize(
    ("question", "window"),
    [
        ("Did I pass a bus in the last 10 minutes?", timedelta(minutes=10)),
        ("Was there a laptop in the last hour?", timedelta(hours=1)),
        ("What did I see in the past 30 seconds?", timedelta(seconds=30)),
        ("هل مررت بحافلة خلال 5 دقائق؟", timedelta(minutes=5)),
        ("ماذا رأيت في آخر ٣ دقائق؟", timedelta(minutes=3)),
        ("What did I pass?", None),
    ],
)
def test_time_window_is_applied_to_memory_query(question, window) -> None:
    assert parse_time_window(question) == window
    plan = plan_question_retrieval(question, detection_vocabulary=VOCAB, now=NOW)
    if window is not None and plan.observation_query is not None:
        assert plan.observation_query.since == NOW - window


def test_safety_questions_never_trigger_object_retrieval() -> None:
    plan = plan_question_retrieval("Is it safe to walk past the dog?", detection_vocabulary=VOCAB, now=NOW)
    assert plan.routed_intent == "safety"
    assert plan.target_label is None
    assert plan.run_visual_memory_query is False
