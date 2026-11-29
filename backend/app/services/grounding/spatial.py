"""Conservative 2-D adjacency, never physical proximity or distance estimation."""

from app.schemas.evidence import ObjectDetection
from app.schemas.vlm import EvidenceFrame


def image_neighbors(
    frame: EvidenceFrame, target: str | None, *, min_confidence: float,
) -> list[ObjectDetection]:
    """Confident side-by-side boxes in ONE clear image, with a unique anchor.

    Require a small horizontal image gap and substantial vertical overlap.
    Overlapping/contained boxes cannot establish adjacency. These are image
    coordinates only: perspective/depth and real-world distances are unknown.
    """
    if target is None or frame.quality_issues or frame.detection_status not in (None, "ok"):
        return []
    anchors = [d for d in frame.detections if d.label == target]
    if len(anchors) != 1 or anchors[0].confidence < min_confidence:
        return []
    anchor = anchors[0].bbox
    neighbors = []
    for detection in frame.detections:
        if detection.label == target or detection.confidence < min_confidence:
            continue
        box = detection.bbox
        height = min(anchor.y_max - anchor.y_min, box.y_max - box.y_min)
        overlap = min(anchor.y_max, box.y_max) - max(anchor.y_min, box.y_min)
        gap = max(box.x_min - anchor.x_max, anchor.x_min - box.x_max)
        if height > 0 and overlap / height >= 0.5 and 0 <= gap <= 0.04:
            neighbors.append(detection)
    return neighbors
