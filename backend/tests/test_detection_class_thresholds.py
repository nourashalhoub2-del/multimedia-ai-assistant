"""Per-class detection thresholds (open-vocabulary detectors such as YOLO-World)."""

from __future__ import annotations

import pytest

from app.services.vision.providers import (
    DetectionConfig,
    RawDetection,
    normalize_detections,
    parse_class_thresholds,
)

LABELS = frozenset({"door", "closed door", "tv", "window"})


def _raw(label: str, conf: float) -> RawDetection:
    return RawDetection(label=label, confidence=conf, box=(0.1, 0.1, 0.5, 0.5), normalized=True)


def test_parse_class_thresholds() -> None:
    assert parse_class_thresholds("door:0.2, closed door:0.25") == (("door", 0.2), ("closed door", 0.25))
    assert parse_class_thresholds("") == ()
    with pytest.raises(ValueError):
        parse_class_thresholds("door")


def test_per_class_override_keeps_low_door_but_filters_others() -> None:
    config = DetectionConfig(min_confidence=0.35, class_min_confidence=(("door", 0.2), ("closed door", 0.2)))
    raw = [_raw("door", 0.23), _raw("closed door", 0.29), _raw("tv", 0.30), _raw("window", 0.4)]
    out = normalize_detections(raw, allowed_labels=LABELS, width=100, height=100, config=config)
    assert sorted(d.label for d in out) == ["closed door", "door", "window"]


def test_lowest_threshold_and_validation() -> None:
    config = DetectionConfig(min_confidence=0.35, class_min_confidence=(("door", 0.2),))
    assert config.lowest_threshold == 0.2
    assert config.threshold_for("tv") == 0.35
    with pytest.raises(ValueError):
        DetectionConfig(class_min_confidence=(("door", 1.5),))
