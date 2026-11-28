"""Validate diagnostic visibility and unchanged decisions; no physical-model claims."""
import json
import logging

import pytest

from app.services.questions import history_trace
from tests.integration.postgresql.test_historical_book_retrieval import world, ask, dashboard  # noqa: F401
from tests.integration.postgresql.test_visual_retention_integrity import setup_memory  # noqa: F401

pytestmark = pytest.mark.postgresql


@pytest.mark.parametrize("confidence,quality,reason", [
    (0.69, [], "below_historical_confidence"),
    (0.9, ["image_blurry"], "historical_capture_quality"),
    (0.9, [], None),
])
@pytest.mark.parametrize("age", [21, 81])
def test_trace_explains_dashboard_and_grounding_without_changing_answer(world, monkeypatch, confidence, quality, reason, age):
    w = world
    book = w.seed(0, "book", confidence=confidence, quality=quality)
    dark = w.seed(age-1, quality=["image_too_dark", "image_blurry"])
    w.clock.advance(age)
    baseline = ask(w)
    events = []

    class Capture(logging.Handler):
        def emit(self, record):
            message = record.getMessage()
            if message.startswith("history_trace "):
                events.append(json.loads(message.split(" ", 1)[1]))

    monkeypatch.setenv("VIEWSENSE_HISTORY_TRACE", "1")
    handler = Capture()
    history_trace.diagnostic_logger.addHandler(handler)
    try:
        assert dashboard(w)
        answer = ask(w)
    finally:
        history_trace.diagnostic_logger.removeHandler(handler)
    assert answer["uncertainty"] == baseline["uncertainty"]
    assert answer["evidence_refs"] == baseline["evidence_refs"]
    assert {"postgres_query", "postgres_rebuilt", "dashboard_observations", "recent_store",
            "retrieval_plan", "retrieved_candidates", "assembled_context", "selection",
            "historical_grounding", "answer"} <= {e["stage"] for e in events}
    assert not any(e["stage"] == "postgres_trace_error" for e in events)
    plan = next(e for e in events if e["stage"] == "retrieval_plan")
    assert plan["label"] == "book" and plan["routed_intent"] == "history"
    assert plan["run_memory"] and not plan["run_semantic"]
    grounding = next(e for e in events if e["stage"] == "historical_grounding")
    decision = next(d for d in grounding["decisions"] if d["frame_id"] == str(book.frame_id))
    assert decision["rejections"] == ([reason] if reason else [])
    assert decision["accepted"] is (reason is None)
    assert decision["possible"] is (0.35 <= confidence < 0.70 and not quality)
    raw = next(e for e in events if e["stage"] == "postgres_query")
    candidate = next(c for c in raw["candidates"] if c["frame_id"] == str(book.frame_id))
    assert candidate["purge_after"] and candidate["metadata"]["detection_provider"]
    assert candidate["metadata"]["sql_detections"][0]["confidence"] == pytest.approx(confidence)
    historical_sql = next(e for e in events if e["stage"] == "postgres_query"
                          and e["labels"] == ["book"] and e["request_id"] is not None)
    excluded = next(c for c in historical_sql["candidates"] if c["frame_id"] == str(dark.frame_id))
    assert "at_or_after_query_until" in excluded["rejections"]
    assert "sql_label_not_matched" in excluded["rejections"]
    serialized = json.dumps(events)
    for forbidden in ("Did you see", str(w.session.session_id), "access_token", "ocr_lines", "clip_embedding"):
        assert forbidden not in serialized


def test_trace_requires_explicit_local_opt_in(monkeypatch):
    monkeypatch.delenv("VIEWSENSE_HISTORY_TRACE", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    assert not history_trace.enabled()
    monkeypatch.setenv("VIEWSENSE_HISTORY_TRACE", "1")
    assert history_trace.enabled()
    monkeypatch.setenv("APP_ENV", "production")
    assert not history_trace.enabled()
