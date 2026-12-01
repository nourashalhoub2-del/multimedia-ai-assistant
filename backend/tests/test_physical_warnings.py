"""Synthetic regression evidence; real phone delivery still needs physical testing."""
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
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


@pytest.mark.parametrize("label,phrase", [("door", "Door ahead."), ("closed door", "Door ahead.")])
def test_detector_door_labels_confidence_size_and_shared_cooldown(label, phrase):
    clock = Clock()
    alerts = service(clock)
    assert alerts.observe(frame(clock, label, width=0.2, height=0.4))[0].severity == "information"
    assert alerts.observe(frame(clock, label, confidence=0.349)) == []
    event = alerts.observe(frame(clock, label, confidence=0.35))[0]
    assert event.spoken_message == phrase and event.value == "door" and event.announce
    clock.advance(19)
    assert alerts.observe(frame(clock, "closed door")) == []
    clock.advance(1)
    assert alerts.observe(frame(clock, "door"))[0].spoken_message == "Door ahead."


def test_small_door_does_not_invent_a_door_warning_on_a_later_wall():
    clock = Clock()
    alerts = service(clock)
    assert alerts.observe(frame(clock, "door", width=0.1, height=0.4)) == []
    clock.advance(2)
    events = alerts.observe(frame(clock, "wall", confidence=0.9, width=0.8, height=0.9))
    assert not any(e.alert_type == "closed_door" for e in events)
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
    assert alerts.observe(frame(clock, "wall", confidence=0.349, width=0.5, height=1)) == []
    assert alerts.observe(frame(clock, "wall", confidence=0.35, width=0.5, height=1))[0].alert_type == "wall"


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
    assert not any(e.announce for e in alerts.observe(_frame(SID, texts=[("STOP", 0.499)])))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows stable launcher")
@pytest.mark.parametrize("class_thresholds", [None, "door:0.3,open door:0.4"])
@pytest.mark.parametrize("blur_threshold", [None, "0.025"])
def test_launcher_exports_effective_alert_flags_to_python_child(tmp_path, class_thresholds, blur_threshold):
    # Existence-only dry run; no providers load these empty model placeholders.
    for name in ["yolo-world/yolo-world-s.onnx", "openclip/open_clip_pytorch_model.bin"]:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    for name in ["PP-OCRv5_mobile_det", "en_PP-OCRv5_mobile_rec", "PP-LCNet_x1_0_textline_ori",
                 "arabic_PP-OCRv5_mobile_rec"]:
        (tmp_path / "ocr/paddlex-cache/official_models" / name).mkdir(parents=True)
    (tmp_path / "speech/faster-whisper-tiny").mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("VISION_", "EMBEDDING_", "STT_", "VLM_", "VIEWSENSE_", "ALERT_"))}
    env.update(VIEWSENSE_DEMO_LAN_IP="127.0.0.1", VIEWSENSE_DEMO_MODEL_ROOT=str(tmp_path),
               VIEWSENSE_DEMO_PYTHON=sys.executable, VIEWSENSE_DEMO_CHECK_ONLY="1")
    if class_thresholds is not None:
        env["VISION_DETECTOR_CLASS_MIN_CONFIDENCE"] = class_thresholds
    if blur_threshold is not None:
        env["VISION_BLUR_MIN_SHARPNESS"] = blur_threshold
    launcher = Path(__file__).resolve().parents[2] / "scripts/start-viewsense-postgres.cmd"
    result = subprocess.run(["cmd.exe", "/d", "/c", str(launcher)], env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, "Launcher dry run failed (output omitted to protect local configuration)"
    for expected in ["proactive_alerts_enabled= True", "proximity_only= False", "door_area= 0.35",
                     "door_height= 0.0", "door_confidence= 0.2", "wall_area= 0.4",
                     "blur_min_sharpness= " + (blur_threshold or "0.01"),
                     "warning_classes= wall,door,closed door,camera_blocked",
                     "detector_class_min_confidence= " + (class_thresholds or "door:0.2,closed door:0.2,open door:0.25")]:
        assert expected in result.stdout
