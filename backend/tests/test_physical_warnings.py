"""Synthetic regression evidence; real phone delivery still needs physical testing."""
import json
import logging
from uuid import uuid4

import pytest

from app.schemas.evidence import BoundingBox, ObjectDetection
from app.services.alerts import AlertPolicy, ProactiveAlertService
from tests.test_proactive_alerts import Clock, SID, _frame


def frame(clock, label=None, confidence=0.43, width=0.5, height=0.8, sid=SID):
    return _frame(sid).model_copy(update={"captured_at": clock(), "detections": [] if label is None else [
        ObjectDetection(label=label, confidence=confidence,
                        bbox=BoundingBox(x_min=0, y_min=0, x_max=width, y_max=height))]})


def service(clock):
    return ProactiveAlertService(AlertPolicy(door_min_area=0.25, door_min_height=0.7,
                                            closed_door_min_probability=1.0), clock=clock)


@pytest.mark.parametrize("label,phrase", [("door", "Door ahead."), ("closed door", "Closed door ahead.")])
def test_detector_door_labels_confidence_size_and_shared_cooldown(label, phrase):
    clock = Clock()
    alerts = service(clock)
    assert alerts.observe(frame(clock, label, width=0.2, height=0.4)) == []
    assert alerts.observe(frame(clock, label, confidence=0.349)) == []
    event = alerts.observe(frame(clock, label, confidence=0.35))[0]
    assert event.spoken_message == phrase and event.value == label and event.announce
    clock.advance(19)
    assert alerts.observe(frame(clock, "closed door")) == []
    clock.advance(1)
    assert alerts.observe(frame(clock, "door"))[0].spoken_message == "Door ahead."


def test_far_door_to_large_wall_bridges_label_loss_and_expires():
    clock = Clock()
    alerts = service(clock)
    assert alerts.observe(frame(clock, "door", width=0.2, height=0.4)) == []
    clock.advance(2)
    events = alerts.observe(frame(clock, "wall", confidence=0.9, width=0.8, height=0.9))
    assert next(e for e in events if e.alert_type == "closed_door").spoken_message == "Door ahead."
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(frame(clock, "wall", sid=uuid4(), confidence=0.9)))
    alerts.forget_session(SID)
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(frame(clock, "wall", confidence=0.9)))
    alerts.forget_session(SID)
    alerts.observe(frame(clock, "door", width=0.2, height=0.4))
    clock.advance(3.01)
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(frame(clock, "wall", confidence=0.9)))


def test_far_close_wall_and_missing_door_do_not_repeat_or_extend_memory():
    clock = Clock()
    alerts = service(clock)
    alerts.observe(frame(clock, "door", width=0.2, height=0.4))
    clock.advance(1)
    assert alerts.observe(frame(clock, "door"))[0].spoken_message == "Door ahead."
    clock.advance(1)
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(frame(clock, "wall", confidence=0.9)))
    assert alerts.observe(frame(clock)) == []
    # Empty frames after a far sighting alone must not create an approach.
    alerts.forget_session(SID)
    alerts.observe(frame(clock, "door", width=0.2, height=0.4))
    assert alerts.observe(frame(clock)) == []
    clock.advance(30)
    assert alerts.observe(frame(clock)) == []


def test_debug_trace_has_gates_and_cooldown_without_private_ocr(caplog):
    clock = Clock()
    alerts = service(clock)
    evidence = frame(clock, "door").model_copy(update={"ocr_lines": _frame(SID, texts=[("private EXIT contents", 0.9)]).ocr_lines})
    with caplog.at_level(logging.DEBUG, logger="app.services.alerts.service"):
        alerts.observe(evidence)
        alerts.observe(evidence)
    trace = json.loads(caplog.records[-1].message.split("proactive_alert_frame ", 1)[1])
    assert trace["detections"][0]["door_size_pass"]
    assert trace["detections"][0]["door_confidence_pass"]
    assert trace["candidates"][0]["decision"] == "cooldown"
    assert "private" not in caplog.text


def test_wall_threshold_is_configurable_and_requires_confidence():
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(wall_min_area=0.5), clock=clock)
    assert alerts.observe(frame(clock, "wall", confidence=0.9, width=0.49, height=1)) == []
    assert alerts.observe(frame(clock, "wall", confidence=0.59, width=0.5, height=1)) == []
    assert alerts.observe(frame(clock, "wall", confidence=0.6, width=0.5, height=1))[0].alert_type == "wall"


@pytest.mark.parametrize("text", ["eXiT", "خروج"])
def test_sign_repeats_once_per_keyword_cooldown(text):
    clock = Clock()
    alerts = service(clock)
    evidence = _frame(SID, texts=[(text, 0.6)])
    assert alerts.observe(evidence)[0].alert_type == "sign"
    clock.advance(19)
    assert alerts.observe(evidence) == []
    clock.advance(1)
    assert alerts.observe(evidence)[0].alert_type == "sign"
    assert not any(e.announce for e in alerts.observe(_frame(SID, texts=[("STOP", 0.599)])))
