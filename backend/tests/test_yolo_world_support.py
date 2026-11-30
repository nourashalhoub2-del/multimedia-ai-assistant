"""YOLO-World (open-vocabulary) export support: fake ONNX runtime, vocabulary, door alerts.

No real model is loaded. This shows the existing yolo_onnx provider accepts a
YOLO-World-style export (multi-word names, [1, 4+N, 8400]); it does NOT show
detection quality on real scenes.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import numpy as np
import pytest

from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.vision.onnx_yolo import decode_output, letterbox, unletterbox
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import normalize_detections
from tests.test_vision_providers_fake_runtime import fake_onnxruntime, red_image

_REPO = Path(__file__).resolve().parents[2]
VOCAB = _REPO / "scripts" / "yolo_world_vocabulary.txt"


def _export_module():
    spec = importlib.util.spec_from_file_location("export_yolo_world", _REPO / "scripts" / "export_yolo_world.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _vocab() -> list[str]:
    return _export_module().load_vocabulary(VOCAB)


def _names_literal(names: list[str]) -> str:
    return repr(dict(enumerate(names)))


# ----- vocabulary ---------------------------------------------------------------------------

def test_vocabulary_has_required_classes_and_no_duplicates() -> None:
    names = _vocab()
    assert 55 <= len(names) <= 150  # all 80 COCO classes + extras (114 today)
    assert len(set(names)) == len(names)
    for required in ("door", "closed door", "open door", "window", "stairs", "exit sign", "fire extinguisher"):
        assert required in names
    assert not any("face" in n for n in names)


def test_load_vocabulary_strips_comments_and_case(tmp_path) -> None:
    f = tmp_path / "v.txt"
    f.write_text("# header\nDoor\n  closed   door # note\n\ndoor\n", encoding="utf-8")
    assert _export_module().load_vocabulary(f) == ["door", "closed door"]


def test_export_refuses_output_inside_repo() -> None:
    assert _export_module().main(["--out", str(_REPO / "backend" / "x.onnx")]) == 2


# ----- ONNX layout --------------------------------------------------------------------------

@pytest.mark.parametrize("source_size", [(13, 7), (7, 13), (31, 19), (10, 10)])
def test_world_letterbox_matches_ultralytics_linear_rgb(source_size) -> None:
    import cv2

    width, height = source_size
    rgb = np.random.default_rng(42).integers(0, 256, (height, width, 3), dtype=np.uint8)
    image = DecodedImage(width, height, rgb.tobytes())
    tensor, lb = letterbox(image, (10, 10), interpolation="linear")
    scale = min(10 / height, 10 / width)
    new_w, new_h = round(width * scale), round(height * scale)
    top, bottom = round((10 - new_h) / 2 - 0.1), round((10 - new_h) / 2 + 0.1)
    left, right = round((10 - new_w) / 2 - 0.1), round((10 - new_w) / 2 + 0.1)
    expected = cv2.copyMakeBorder(
        cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_LINEAR),
        top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114))
    assert tensor.dtype == np.float32
    np.testing.assert_array_equal(tensor, expected.transpose(2, 0, 1)[None].astype(np.float32) / 255)
    # Integer pad offsets must also invert correctly when padding is odd.
    box = np.array([[left, top, left + width * scale, top + height * scale]])
    np.testing.assert_allclose(unletterbox(box, lb), [[0, 0, width, height]])


@pytest.mark.parametrize("head", ["WorldDetect", "Detect", None])
def test_only_world_head_selects_linear_resize(monkeypatch, tmp_path, head) -> None:
    from types import SimpleNamespace

    from app.services.vision.onnx_yolo import OnnxYoloDetector
    from tests.test_vision_providers_fake_runtime import SEEN

    runtime = fake_onnxruntime()
    metadata = {"names": "{0: 'person', 1: 'door'}"}
    if head:
        metadata["head"] = head
    runtime.InferenceSession.get_modelmeta = lambda self: SimpleNamespace(custom_metadata_map=metadata)
    monkeypatch.setitem(sys.modules, "onnxruntime", runtime)
    model = tmp_path / "detector.onnx"
    model.write_bytes(b"fake")
    detector = OnnxYoloDetector(model)
    rgb = np.random.default_rng(43).integers(0, 256, (7, 13, 3), dtype=np.uint8)
    image = DecodedImage(13, 7, rgb.tobytes())
    detector.detect(image)
    expected, _ = letterbox(image, (640, 640),
                            interpolation="linear" if head == "WorldDetect" else "nearest")
    np.testing.assert_array_equal(SEEN["input"], expected)
    if head != "WorldDetect":
        # Existing pixel mapping is preserved for YOLOv8n, including absent metadata.
        scale = 640 / 13
        ys = np.minimum((np.arange(round(7 * scale)) + 0.5) / scale, 6).astype(int)
        xs = np.minimum((np.arange(640) + 0.5) / scale, 12).astype(int)
        top = round((640 - len(ys)) / 2 - 0.1)
        np.testing.assert_array_equal(SEEN["input"][0, :, top:top + len(ys)],
                                      rgb[ys][:, xs].transpose(2, 0, 1).astype(np.float32) / 255)


def test_world_scores_are_probabilities_and_nms_keeps_other_classes() -> None:
    names = _vocab()
    out = np.zeros((1, 4 + len(names), 8400), np.float32)
    for anchor, label, confidence in [(0, "chair", 0.8), (1, "chair", 0.7),
                                       (2, "laptop", 0.6), (3, "door", 0.3)]:
        out[0, :4, anchor] = (320, 320, 100, 200)
        out[0, 4 + names.index(label), anchor] = confidence
    boxes, scores, classes = decode_output(out, num_classes=len(names), score_threshold=0.25,
                                           iou_threshold=0.45, max_detections=100)
    assert [names[int(c)] for c in classes] == ["chair", "laptop", "door"]
    assert scores.tolist() == pytest.approx([0.8, 0.6, 0.3])
    np.testing.assert_allclose(boxes, [[270, 220, 370, 420]] * 3)

def test_decode_yolov8_layout_with_open_vocabulary_class_count() -> None:
    n = len(_vocab())
    out = np.zeros((1, 4 + n, 8400), dtype=np.float32)
    out[0, :4, 7] = (320, 320, 100, 200)
    out[0, 4 + 1, 7] = 0.81  # "closed door"
    boxes, scores, classes = decode_output(out, num_classes=n, score_threshold=0.25, iou_threshold=0.45, max_detections=10)
    assert classes.tolist() == [1] and scores.tolist() == pytest.approx([0.81])
    assert boxes[0].tolist() == pytest.approx([270, 220, 370, 420])


def test_onnx_detector_reads_yolo_world_names(monkeypatch, tmp_path) -> None:
    names = _vocab()
    out = np.zeros((1, 4 + len(names), 8400), dtype=np.float32)
    out[0, :4, 0] = (240, 320, 160, 160)
    out[0, 4 + names.index("closed door"), 0] = 0.9
    out[0, :4, 1] = (400, 320, 60, 60)
    out[0, 4 + names.index("window"), 1] = 0.7
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime(names=_names_literal(names), output=out))
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    model = tmp_path / "yolo-world-s.onnx"
    model.write_bytes(b"fake")
    det = OnnxYoloDetector(model)
    assert {"closed door", "window", "exit sign", "fire extinguisher"} <= det.labels
    image = red_image()
    found = normalize_detections(det.detect(image), allowed_labels=det.labels, width=image.width, height=image.height)
    assert sorted(d.label for d in found) == ["closed door", "window"]


# ----- door alerts from detector boxes -------------------------------------------------------

BOX = BoundingBox(x_min=0.2, y_min=0.1, x_max=0.6, y_max=0.9)
SID = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")


def _frame(labels) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(), session_id=SID, captured_at=datetime.now(timezone.utc),
        detections=[ObjectDetection(label=lbl, confidence=c, bbox=BOX) for lbl, c in labels],
        provenance=EvidenceProvenance(
            pipeline_version="t", processed_width=64, processed_height=48,
            detection=AnalysisRun(provider="yolo-onnx", status="ok"), ocr=AnalysisRun(provider="none", status="ok"),
        ),
    )


def test_closed_door_box_triggers_closed_door_alert_without_clip() -> None:
    svc = ProactiveAlertService(AlertPolicy())
    events = svc.observe(_frame([("closed door", 0.72)]))
    assert [e.alert_type for e in events] == ["closed_door"]
    assert events[0].confidence == pytest.approx(0.72)
    assert events[0].message == "Closed door ahead."
    assert events[0].spoken_message == "Closed door ahead."


def test_low_confidence_or_plain_door_box_does_not_claim_closed() -> None:
    svc = ProactiveAlertService(AlertPolicy())
    assert svc.observe(_frame([("closed door", 0.3)])) == []
    other = ProactiveAlertService(AlertPolicy())
    events = other.observe(_frame([("door", 0.9), ("window", 0.9)]))
    assert [e.alert_type for e in events] == ["closed_door"]
    assert events[0].value == "door"
    assert events[0].message == events[0].spoken_message == "Door ahead."


def test_door_and_window_boxes_surface_as_new_objects_after_baseline() -> None:
    svc = ProactiveAlertService(AlertPolicy())
    svc.observe(_frame([]))
    events = svc.observe(_frame([("open door", 0.8), ("window", 0.7)]))
    assert sorted(e.message for e in events) == ["New object in view: window", "Open door ahead."]
    assert next(e for e in events if e.value == "open door").severity == "information"


def test_detector_threshold_is_validated() -> None:
    with pytest.raises(ValueError):
        AlertPolicy(detector_closed_door_min_confidence=1.5)
