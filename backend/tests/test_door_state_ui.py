"""Synthetic door/quality regressions. No external calibration images are used."""
import pytest

from app.services.alerts import AlertPolicy, ProactiveAlertService
from tests.test_physical_warnings import frame
from tests.test_proactive_alerts import Clock
from tests.test_warning_retest import CropEncoder
from PIL import Image
from tests.fixtures.door_crops import door_image


@pytest.mark.parametrize("width,height,severity", [(.1875, .8, "information"), (.5, .8, "warning")])
def test_door_area_only_gate(width, height, severity):
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    event = alerts.observe(frame(clock, "door", width=width, height=height))[0]
    assert event.severity == severity and event.announce


def test_area_gate_is_configurable_and_height_never_overrides_it():
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(door_min_area=.6, door_min_height=.01), clock=clock)
    event = alerts.observe(frame(clock, "door", width=.5, height=.8))[0]
    assert event.severity == "information"


@pytest.mark.parametrize("label", ["door", "closed door", "open door"])
@pytest.mark.parametrize("color,expected", [((255,0,0), "Closed door ahead."), ((0,255,0), "Open door ahead."),
                                         ((184,178,0), "Door ahead.")])
def test_detector_wording_does_not_influence_crop_state(label, color, expected):
    clock = Clock()
    encoder = CropEncoder()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock, clip_text_encoder=encoder)
    image = door_image(color)
    event = alerts.observe(frame(clock, label), preview_rgb=(image.tobytes(),10,10))[0]
    assert event.spoken_message == expected
    assert event.severity == ("information" if expected.startswith("Open") else "warning")


def test_strict_margin_is_configurable_and_missing_pixels_never_use_detector_state():
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(door_state_min_margin=.001), clock=clock, clip_text_encoder=CropEncoder())
    image = Image.new("RGB", (10,10), (184,178,0))
    assert alerts.observe(frame(clock, "open door"), preview_rgb=(image.tobytes(),10,10))[0].value == "closed door"
    other = ProactiveAlertService(AlertPolicy(), clock=clock)
    assert other.observe(frame(clock, "closed door"))[0].value == "door"


def test_crop_cache_lasts_three_seconds_per_session_and_box_position():
    from uuid import uuid4
    clock = Clock()
    encoder = CropEncoder()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock, clip_text_encoder=encoder)
    image = Image.new("RGB", (10,10), (255,0,0))
    preview = (image.tobytes(),10,10)
    alerts.observe(frame(clock, "door"), preview_rgb=preview)
    clock.advance(2)
    alerts.observe(frame(clock, "open door"), preview_rgb=preview)
    assert len(encoder.crops) == 1
    alerts.observe(frame(clock, "door", width=.9), preview_rgb=preview)
    assert len(encoder.crops) == 2
    alerts.observe(frame(clock, "door", sid=uuid4()), preview_rgb=preview)
    assert len(encoder.crops) == 3
    clock.advance(2)
    alerts.observe(frame(clock, "door"), preview_rgb=preview)
    assert len(encoder.crops) == 4


def test_optional_prototype_average_and_unset_hook(monkeypatch):
    from app.services.alerts import door_calibration
    result = door_calibration.average_prototype([[1., 0.], [1., 0.]])
    assert result == [1., 0.]
    monkeypatch.setattr(door_calibration, "load_prototypes", lambda *args: pytest.fail("unset calibration accessed files"))
    clock = Clock()
    image = Image.new("RGB", (10,10), (255,0,0))
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock, clip_text_encoder=CropEncoder())
    assert alerts.observe(frame(clock, "door"), preview_rgb=(image.tobytes(),10,10))[0].value == "closed door"


@pytest.mark.parametrize("label", ["laptop", "tv", "monitor", "keyboard", "mouse", "cell phone", "book", "remote", "cup", "bottle", "light switch", "power outlet"])
def test_desktop_and_small_objects_cannot_be_enabled_as_proximity_obstacles(label):
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(obstacle_labels=(label, "chair")), clock=clock)
    assert not any(e.announce for e in alerts.observe(frame(clock, label, confidence=.9, width=.8, height=.8)))


def test_large_chair_warns_and_all_supported_obstacles_exist_in_detector_vocabulary():
    from pathlib import Path
    from app.services.alerts.service import OBSTACLE_VOCABULARY
    path = Path(__file__).resolve().parents[2]/"scripts/yolo_world_vocabulary.txt"
    labels = {line.strip() for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")}
    assert OBSTACLE_VOCABULARY <= labels
    clock = Clock()
    assert any(e.alert_type == "proximity" for e in ProactiveAlertService(clock=clock).observe(
        frame(clock, "chair", confidence=.9, width=.8, height=.8)))
