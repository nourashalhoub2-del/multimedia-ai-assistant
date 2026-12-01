"""Round 2 (B3): very close door/wall and camera-blocked detection with synthetic frames.

Synthetic pixels only; thresholds follow the phone log ranges (normal vision_sharpness
median 0.01-0.35, dark/blocked 0.0004-0.0015). Real behaviour needs a phone test.
"""

from __future__ import annotations

import json
import logging
import random
from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from app.schemas.evidence import BoundingBox, ObjectDetection, OcrLine
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.alerts.change import frame_texture
from tests.test_proactive_alerts import Clock, _frame

W, H = 96, 72


def uniform(color=(128, 110, 90)):
    return Image.new("RGB", (W, H), color).tobytes(), W, H


def textured(dark=False):
    """A room-like scene: furniture edges, a window; optionally dim."""
    image = Image.new("RGB", (W, H), (35, 30, 28) if dark else (170, 160, 150))
    draw = ImageDraw.Draw(image)
    scale = 0.3 if dark else 1.0
    for x0, y0, x1, y1, c in [(5, 30, 40, 70, 90), (50, 10, 90, 40, 230), (60, 45, 80, 70, 20)]:
        v = int(c * scale)
        draw.rectangle((x0, y0, x1, y1), fill=(v, v, v))
    return image.tobytes(), W, H


def noisy_dark():
    """A covered lens in a dark room: sensor noise, no structure."""
    rng = random.Random(4)
    data = bytes(min(255, max(0, 6 + rng.randint(-5, 5))) for _ in range(W * H * 3))
    return data, W, H


def frame(clock, sid, *, sharpness, detections=(), issues=(), texts=()):
    evidence = _frame(sid).model_copy(update={"captured_at": clock()})
    provenance = evidence.provenance.model_copy(update={"sharpness": sharpness, "quality_issues": list(issues)})
    return evidence.model_copy(update={
        "provenance": provenance,
        "detections": [ObjectDetection(label=label, confidence=conf, bbox=box) for label, conf, box in detections],
        "ocr_lines": [OcrLine(text=t, confidence=0.9, bbox=BoundingBox(x_min=0, y_min=0, x_max=.2, y_max=.1))
                      for t in texts],
    })


def box(area_side):
    margin = (1 - area_side) / 2
    return BoundingBox(x_min=margin, y_min=margin, x_max=1 - margin, y_max=1 - margin)


def kinds(events):
    return [(e.alert_type, e.severity, e.spoken_message) for e in events]


# ----- texture measurement ----------------------------------------------------------------

def test_texture_separates_flat_from_structured_frames() -> None:
    flat, room, dim_room, covered = (frame_texture(*f) for f in (uniform(), textured(), textured(dark=True), noisy_dark()))
    assert flat.edge_density == 0 and flat.contrast == 0
    assert covered.edge_density <= 0.03 and covered.contrast <= 12  # noise averages out
    assert room.edge_density > 0.03 or room.contrast > 12
    assert dim_room.contrast > 12 or dim_room.edge_density > 0.03
    assert dim_room.brightness < 0.2  # dim, yet structured


@pytest.mark.parametrize("pixels, sharpness, flat", [
    (uniform(), 0.0008, True),             # door/wall filling the view, blurred
    (noisy_dark(), 0.0005, True),          # finger/pocket over the lens
    (uniform(), 0.02, False),              # flat but still sharp: a normal plain wall
    (textured(), 0.0008, False),           # unsharp but structured
    (textured(dark=True), 0.0012, False),  # normal dim room: darkness alone never counts
    (textured(dark=True), 0.015, False),
])
def test_flat_needs_low_texture_and_low_sharpness_together(pixels, sharpness, flat) -> None:
    service = ProactiveAlertService(AlertPolicy())
    assert service.is_flat(frame_texture(*pixels), sharpness) is flat


# ----- camera blocked for about a second ---------------------------------------------------

def test_camera_blocked_needs_about_one_second_of_flat_frames() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    assert alerts.observe(frame(clock, sid, sharpness=0.0006), preview_rgb=uniform()) == []
    clock.advance(1)
    event, = alerts.observe(frame(clock, sid, sharpness=0.0006), preview_rgb=uniform())
    assert (event.alert_type, event.severity, event.spoken_message) == (
        "camera_blocked", "warning", "Something very close to the camera.")
    clock.advance(1)
    assert alerts.observe(frame(clock, sid, sharpness=0.0006), preview_rgb=uniform()) == []  # cooldown


def test_a_textured_frame_resets_the_blocked_timer() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    alerts.observe(frame(clock, sid, sharpness=0.0006), preview_rgb=uniform())
    clock.advance(0.5)
    alerts.observe(frame(clock, sid, sharpness=0.05), preview_rgb=textured())
    clock.advance(0.5)
    assert alerts.observe(frame(clock, sid, sharpness=0.0006), preview_rgb=uniform()) == []


@pytest.mark.parametrize("pixels, sharpness", [
    (textured(dark=True), 0.0012),  # dim room, very low sharpness: still not blocked
    (textured(dark=True), 0.02),
    (uniform((20, 20, 20)), 0.02),  # dark, flat-looking, but sharp enough
])
def test_dim_room_never_reports_camera_blocked(pixels, sharpness) -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = []
    for _ in range(5):
        events += alerts.observe(frame(clock, sid, sharpness=sharpness, issues=["image_too_dark"]),
                                 preview_rgb=pixels)
        clock.advance(1)
    assert events == []


def test_flat_frame_with_recognised_content_is_not_blocked() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = []
    for _ in range(3):
        events += alerts.observe(frame(clock, sid, sharpness=0.0006, texts=["EXIT"]), preview_rgb=uniform())
        clock.advance(1)
    assert not any(e.alert_type == "camera_blocked" for e in events)


# ----- large-box memory --------------------------------------------------------------------

@pytest.mark.parametrize("label, spoken, alert_type", [
    ("door", "Door ahead.", "closed_door"),
    ("closed door", "Door ahead.", "closed_door"),
    ("wall", "Wall close ahead.", "wall"),
])
def test_growing_box_then_vanish_into_flat_frame_warns_once(label, spoken, alert_type) -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = []
    # Approach: the box grows (0.16 -> 0.25 of the image) but never reaches warning size.
    for side in (0.4, 0.45, 0.5):
        events += alerts.observe(frame(clock, sid, sharpness=0.05, detections=[(label, 0.4, box(side))]),
                                 preview_rgb=textured())
        clock.advance(0.7)
    assert not [e for e in events if e.severity == "warning"]
    # Too close: the detector loses the box, the frame turns flat and unsharp.
    warned = alerts.observe(frame(clock, sid, sharpness=0.0009, issues=["image_blurry"]), preview_rgb=uniform())
    assert (alert_type, "warning", spoken) in kinds(warned)
    clock.advance(0.7)
    again = alerts.observe(frame(clock, sid, sharpness=0.0009, issues=["image_blurry"]), preview_rgb=uniform())
    assert alert_type not in [e.alert_type for e in again]  # memory used once; cooldown


def test_memory_ignores_shrinking_old_open_or_textured_cases() -> None:
    clock = Clock()

    def run(sides, *, vanish_pixels, vanish_sharpness, gap=0.7, open_state=False):
        sid = uuid4()
        alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
        if open_state:
            alerts._assess_door = lambda evidence, *_a, **_k: (
                (evidence.detections[0], _open()) if evidence.detections else None)
        for side in sides:
            alerts.observe(frame(clock, sid, sharpness=0.05, detections=[("door", 0.4, box(side))]),
                           preview_rgb=textured())
            clock.advance(0.7)
        clock.advance(gap)
        events = alerts.observe(frame(clock, sid, sharpness=vanish_sharpness), preview_rgb=vanish_pixels)
        return [e for e in events if e.severity == "warning"]

    assert run((0.5, 0.45, 0.4), vanish_pixels=uniform(), vanish_sharpness=0.0009) == []  # walking away
    assert run((0.4, 0.5), vanish_pixels=uniform(), vanish_sharpness=0.0009, gap=3.0) == []  # too old
    assert run((0.4, 0.5), vanish_pixels=textured(), vanish_sharpness=0.05) == []  # turned away
    assert run((0.4, 0.5), vanish_pixels=uniform(), vanish_sharpness=0.0009, open_state=True) == []
    assert run((0.2, 0.25), vanish_pixels=uniform(), vanish_sharpness=0.0009) == []  # too small


def _open():
    from app.services.alerts.door import DoorAssessment
    return DoorAssessment("open")


def test_alert_frame_log_explains_memory_and_blocked_decisions(caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="app.services.alerts.service")
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    for side in (0.4, 0.5):
        alerts.observe(frame(clock, sid, sharpness=0.05, detections=[("door", 0.4, box(side))]), preview_rgb=textured())
        clock.advance(0.7)
    alerts.observe(frame(clock, sid, sharpness=0.0009), preview_rgb=uniform())
    traces = [json.loads(r.getMessage().split(" ", 1)[1]) for r in caplog.records
              if r.getMessage().startswith("proactive_alert_frame ")]
    last = traces[-1]
    assert last["box_memory"]["reason"] == "memory_used"
    assert last["camera_blocked"]["reason"] == "waiting_for_sustained_flat_frames"
    assert last["texture"]["edge_density"] == 0
    door, = [c for c in last["candidates"] if c["type"] == "closed_door"]
    assert door["source"] == "large_box_memory" and door["decision"] == "emitted" and door["severity"] == "warning"
    assert traces[0]["box_memory"]["reason"] == "box_visible"
    assert traces[0]["camera_blocked"]["reason"] == "textured_frame"
