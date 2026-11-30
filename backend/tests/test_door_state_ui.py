"""Synthetic door/quality regressions. No external calibration images are used."""
import pytest

from app.services.alerts import AlertPolicy, ProactiveAlertService
from tests.test_physical_warnings import frame
from tests.test_proactive_alerts import Clock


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
