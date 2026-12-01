"""Round 2 (B2): red warnings only for camera-blocked, wall and closed/unknown door."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.evidence import BoundingBox, ObjectDetection, OcrLine
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.alerts.service import DEFAULT_WARNING_CLASSES
from tests.test_proactive_alerts import Clock, _frame

CLOSE = BoundingBox(x_min=0.05, y_min=0.05, x_max=0.95, y_max=0.95)  # 81 % of the image


def close_up(clock, sid, label, confidence=0.9, *, texts=()):
    evidence = _frame(sid).model_copy(update={"captured_at": clock()})
    return evidence.model_copy(update={
        "detections": [ObjectDetection(label=label, confidence=confidence, bbox=CLOSE)],
        "ocr_lines": [OcrLine(text=t, confidence=c, bbox=CLOSE) for t, c in texts],
    })


def warnings(events):
    return [e for e in events if e.severity == "warning"]


@pytest.mark.parametrize("label", [
    "chair", "couch", "sofa", "bed", "tv", "dining table", "table", "laptop", "person",
])
def test_everyday_objects_close_up_never_produce_a_warning(label) -> None:
    clock, sid = Clock(), uuid4()
    service = ProactiveAlertService(AlertPolicy(), clock=clock)
    service.observe(_frame(sid).model_copy(update={"captured_at": clock()}))  # baseline
    clock.advance(1)
    events = service.observe(close_up(clock, sid, label))
    clock.advance(1)
    events += service.observe_detection(close_up(clock, sid, label))
    assert warnings(events) == [], [(e.alert_type, e.value) for e in events]
    assert warnings(service.list_alerts(sid)[0]) == []


@pytest.mark.parametrize("label", ["chair", "couch", "bed", "person"])
def test_proximity_events_are_information_only(label) -> None:
    clock, sid = Clock(), uuid4()
    service = ProactiveAlertService(AlertPolicy(proximity_only=True), clock=clock)
    event, = service.observe(close_up(clock, sid, label))
    assert event.alert_type == "proximity"
    assert event.severity == "information"


def test_wall_close_ahead_is_a_warning() -> None:
    clock, sid = Clock(), uuid4()
    service = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = service.observe(close_up(clock, sid, "wall"))
    assert [(e.alert_type, e.severity) for e in warnings(events)] == [("wall", "warning")]


@pytest.mark.parametrize("label", ["door", "closed door"])
def test_close_door_of_unknown_state_is_a_warning(label) -> None:
    clock, sid = Clock(), uuid4()
    service = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = service.observe(close_up(clock, sid, label))
    door, = [e for e in events if e.alert_type == "closed_door"]
    assert door.severity == "warning"
    assert door.spoken_message == "Door ahead."


def test_crop_classified_open_door_close_up_is_information() -> None:
    from tests.test_door_state_ui import CropEncoder, door_image, frame

    clock = Clock()
    service = ProactiveAlertService(AlertPolicy(), clock=clock, clip_text_encoder=CropEncoder())
    image = door_image((0, 255, 0))  # the fake crop encoder classifies this as open
    event, = service.observe(frame(clock, "door"), preview_rgb=(image.tobytes(), 10, 10))
    assert event.spoken_message == "Open door ahead."
    assert event.severity == "information"


def test_sign_is_spoken_information_not_a_warning() -> None:
    clock, sid = Clock(), uuid4()
    service = ProactiveAlertService(AlertPolicy(), clock=clock)
    evidence = _frame(sid, texts=[("EXIT", 0.95)]).model_copy(update={"captured_at": clock()})
    sign, = [e for e in service.observe(evidence) if e.alert_type == "sign"]
    assert sign.severity == "information"
    assert sign.announce


@pytest.mark.parametrize("alert_type, value, allowed", [
    ("camera_blocked", None, True),
    ("wall", "wall", True),
    ("closed_door", "closed door", True),
    ("closed_door", "door", True),
    ("closed_door", "open door", False),
    ("proximity", "chair", False),
    ("new_object", "tv", False),
    ("sign", "EXIT", False),
    ("scene_change", "", False),
])
def test_default_allow_list(alert_type, value, allowed) -> None:
    assert ProactiveAlertService(AlertPolicy()).warning_allowed(alert_type, value) is allowed


def test_allow_list_is_configurable_and_never_widened() -> None:
    clock, sid = Clock(), uuid4()
    policy = AlertPolicy(warning_classes=("camera_blocked", "chair"))  # chair is not a hazard class
    service = ProactiveAlertService(policy, clock=clock)
    assert service.warning_allowed("camera_blocked", None)
    assert not service.warning_allowed("wall", "wall")
    assert not service.warning_allowed("proximity", "chair")
    wall, = service.observe(close_up(clock, sid, "wall"))
    assert wall.severity == "information"


def test_setting_default_matches_policy_default() -> None:
    settings = Settings(_env_file=None)
    parsed = tuple(v.strip() for v in settings.alert_warning_classes.split(","))
    assert parsed == DEFAULT_WARNING_CLASSES
