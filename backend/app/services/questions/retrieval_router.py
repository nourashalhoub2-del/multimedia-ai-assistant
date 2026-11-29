"""Task 46 — deterministic question → retrieval plan before VLM (rules + intents).

Maps natural-language questions to bounded visual-memory and semantic search
parameters. No model inference; uses ``grounding.intent`` only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.services.grounding.intent import Intent, classify, classify_with_target, parse_time_window
from app.services.grounding.evidence import SelectionPolicy
from app.services.memory.query import ObservationQuery

SEMANTIC_INTENTS: frozenset[Intent] = frozenset({"similar", "history", "change"})
MEMORY_INTENTS: frozenset[Intent] = frozenset({"history", "find", "count"})

_DEFAULT_RETRIEVAL_LIMIT = 5


@dataclass(frozen=True)
class RetrievalPlan:
    """Which session-scoped retrieval legs to run for one question."""

    intent: Intent
    routed_intent: Intent
    target_label: str | None
    run_visual_memory_query: bool
    observation_query: ObservationQuery | None
    run_semantic_similarity: bool
    semantic_since: datetime | None
    time_window: timedelta | None


def plan_question_retrieval(
    question_text: str,
    *,
    detection_vocabulary: frozenset[str],
    now: datetime,
    retrieval_limit: int = _DEFAULT_RETRIEVAL_LIMIT,
) -> RetrievalPlan:
    """Build retrieval parameters from question text and known labels in recent evidence."""
    intent = classify(question_text)
    routed_intent, target = classify_with_target(question_text, detection_vocabulary)
    window = parse_time_window(question_text)
    since = now - window if window is not None else None

    if intent == "historical_text":
        from app.services.questions.historical_text import history_query
        query = history_query(question_text, now, retrieval_limit)
        return RetrievalPlan(intent, intent, None, query is not None, query,
                             False, None, window)

    observation_query: ObservationQuery | None = None
    run_memory = False
    if target is not None and routed_intent in MEMORY_INTENTS:
        # Current sightings must not crowd older matches out of a bounded page.
        until = now - SelectionPolicy().current_window if routed_intent == "history" else None
        if until is None or since is None or since < until:
            observation_query = ObservationQuery(labels=(target,), since=since, until=until, limit=retrieval_limit)
            run_memory = True
    elif routed_intent == "history" and since is not None:
        observation_query = ObservationQuery(since=since, limit=retrieval_limit)
        run_memory = True

    # A named object's past presence needs label evidence, not similar images.
    run_semantic = intent in SEMANTIC_INTENTS and not (routed_intent == "history" and target is not None)

    return RetrievalPlan(
        intent=intent,
        routed_intent=routed_intent,
        target_label=target,
        run_visual_memory_query=run_memory,
        observation_query=observation_query,
        run_semantic_similarity=run_semantic,
        semantic_since=since if run_semantic else None,
        time_window=window,
    )
