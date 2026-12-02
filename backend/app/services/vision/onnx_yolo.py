"""YOLO object detector on ONNX Runtime (CPU by default; no PyTorch needed).

Why ONNX: ``ultralytics`` pulls in PyTorch (~1-2 GB). An exported YOLO ``.onnx``
file plus ``onnxruntime`` (~15 MB wheel) runs on the development laptop's CPU.

Supported output layouts (auto-detected from the tensor shape):
  * YOLOv8 / YOLO11 export: ``(1, 4 + num_classes, N)`` rows of
    ``cx, cy, w, h, score_0..score_k`` in letterboxed input pixels;
  * end-to-end / NMS-free export (YOLOv10, ``nms=True``): ``(1, N, 6)`` rows of
    ``x0, y0, x1, y1, score, class_id``.

Labels come from the model's embedded ``names`` metadata (Ultralytics exports
include it) or an explicit labels file; a model without labels is refused,
because the evidence contract needs a closed label set.

Nothing is downloaded: the model path must be an existing absolute file. The
pre/post-processing functions are pure numpy and unit-tested on synthetic
tensors; real-model quality is only verified by the opt-in integration test.
"""

from __future__ import annotations

import ast
import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import DetectionConfig, ProviderUnavailable, RawDetection

logger = logging.getLogger(__name__)


def _np():
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise ProviderUnavailable("numpy is not installed", reason="runtime_not_installed") from exc
    return np


# ----- pure pre/post-processing --------------------------------------------------------


@dataclass(frozen=True)
class Letterbox:
    scale: float
    pad_x: float
    pad_y: float
    input_size: tuple[int, int]  # (width, height) of the network input
    source_size: tuple[int, int]  # (width, height) of the decoded image


def letterbox(image: DecodedImage, input_size: tuple[int, int], *, interpolation: str = "nearest"):
    """Resize preserving aspect ratio and pad with grey (114) to ``input_size``.

    Returns ``(tensor, Letterbox)`` where tensor is float32 RGB NCHW in [0, 1].
    WorldDetect exports use Ultralytics' OpenCV bilinear resize. The default
    retains the established preprocessing for existing closed-vocabulary models.
    """
    np = _np()
    if interpolation not in {"nearest", "linear"}:
        raise ValueError("unsupported letterbox interpolation")
    in_w, in_h = input_size
    src = np.frombuffer(image.rgb, dtype=np.uint8).reshape(image.height, image.width, 3)
    scale = min(in_w / image.width, in_h / image.height)
    new_w = max(1, round(image.width * scale))
    new_h = max(1, round(image.height * scale))
    if (new_w, new_h) != (image.width, image.height):
        if interpolation == "linear":
            # Already a backend dependency; do not swap RGB to BGR here.
            import cv2

            resized = cv2.resize(src, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
        else:
            # Keep existing YOLOv8n pixel mapping unchanged.
            ys = np.minimum((np.arange(new_h) + 0.5) / scale, image.height - 1).astype(np.int64)
            xs = np.minimum((np.arange(new_w) + 0.5) / scale, image.width - 1).astype(np.int64)
            resized = src[ys][:, xs]
    else:
        resized = src
    pad_x = (in_w - new_w) / 2.0
    pad_y = (in_h - new_h) / 2.0
    canvas = np.full((in_h, in_w, 3), 114, dtype=np.uint8)
    top, left = int(round(pad_y - 0.1)), int(round(pad_x - 0.1))
    canvas[top : top + new_h, left : left + new_w] = resized
    tensor = canvas.astype(np.float32).transpose(2, 0, 1)[None] / 255.0
    return tensor, Letterbox(scale, float(left), float(top), (in_w, in_h), (image.width, image.height))


def nms(boxes, scores, iou_threshold: float):
    """Greedy non-maximum suppression. ``boxes`` is (N, 4) xyxy. Returns kept indices."""
    np = _np()
    if len(boxes) == 0:
        return np.zeros((0,), dtype=np.int64)
    x0, y0, x1, y1 = boxes[:, 0], boxes[:, 1], boxes[:, 2], boxes[:, 3]
    areas = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    order = np.argsort(-scores, kind="stable")
    keep = []
    while order.size:
        i = order[0]
        keep.append(i)
        rest = order[1:]
        xx0 = np.maximum(x0[i], x0[rest])
        yy0 = np.maximum(y0[i], y0[rest])
        xx1 = np.minimum(x1[i], x1[rest])
        yy1 = np.minimum(y1[i], y1[rest])
        inter = np.clip(xx1 - xx0, 0, None) * np.clip(yy1 - yy0, 0, None)
        union = areas[i] + areas[rest] - inter
        iou = np.where(union > 0, inter / np.maximum(union, 1e-12), 0.0)
        order = rest[iou <= iou_threshold]
    return np.asarray(keep, dtype=np.int64)


def decode_output(
    output,
    *,
    num_classes: int,
    score_threshold: float,
    iou_threshold: float,
    max_detections: int,
):
    """Turn a raw output tensor into (boxes_xyxy, scores, class_ids) in input pixels."""
    np = _np()
    out = np.asarray(output, dtype=np.float32)
    if out.ndim == 3 and out.shape[0] == 1:
        out = out[0]
    if out.ndim != 2:
        raise ValueError("unexpected YOLO output rank")
    if not np.all(np.isfinite(out)):
        raise ValueError("YOLO output contains non-finite values")

    if out.shape[1] == 6 and out.shape[0] != 4 + num_classes:
        # End-to-end layout: rows of x0, y0, x1, y1, score, class (already NMS'd).
        boxes, scores, classes = out[:, :4], out[:, 4], out[:, 5].round().astype(np.int64)
        mask = (scores >= score_threshold) & (classes >= 0) & (classes < num_classes)
        boxes, scores, classes = boxes[mask], scores[mask], classes[mask]
        order = np.argsort(-scores, kind="stable")[:max_detections]
        return boxes[order], scores[order], classes[order]

    if out.shape[0] == 4 + num_classes:
        out = out.T  # (N, 4 + nc)
    elif out.shape[1] != 4 + num_classes:
        raise ValueError("YOLO output does not match the label count")
    class_scores = out[:, 4:]
    classes = class_scores.argmax(axis=1)
    scores = class_scores[np.arange(len(out)), classes]
    mask = scores >= score_threshold
    if not mask.any():
        return np.zeros((0, 4), np.float32), np.zeros((0,), np.float32), np.zeros((0,), np.int64)
    cx, cy, w, h = (out[mask, i] for i in range(4))
    boxes = np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)
    scores, classes = scores[mask], classes[mask]
    # Class-aware NMS via coordinate offsets (boxes of different classes never overlap).
    offset = classes.astype(np.float32)[:, None] * (float(boxes.max()) + 1.0)
    keep = nms(boxes + offset, scores, iou_threshold)[:max_detections]
    return boxes[keep], scores[keep], classes[keep]


def unletterbox(boxes, lb: Letterbox):
    """Map boxes from network-input pixels back to decoded-image pixels (clipped)."""
    np = _np()
    if len(boxes) == 0:
        return boxes
    out = boxes.astype(np.float64).copy()
    out[:, [0, 2]] = (out[:, [0, 2]] - lb.pad_x) / lb.scale
    out[:, [1, 3]] = (out[:, [1, 3]] - lb.pad_y) / lb.scale
    out[:, [0, 2]] = out[:, [0, 2]].clip(0, lb.source_size[0])
    out[:, [1, 3]] = out[:, [1, 3]].clip(0, lb.source_size[1])
    return out


def parse_names_metadata(raw: str) -> dict[int, str]:
    """Parse Ultralytics' ``names`` metadata (a Python dict literal), safely."""
    try:
        value = ast.literal_eval(raw)
    except (ValueError, SyntaxError) as exc:
        raise ProviderUnavailable("model 'names' metadata is not readable", reason="labels_missing") from exc
    if isinstance(value, list):
        value = dict(enumerate(value))
    if not isinstance(value, dict) or not value:
        raise ProviderUnavailable("model 'names' metadata is empty", reason="labels_missing")
    names = {int(k): normalize_label(str(v)) for k, v in value.items()}
    if sorted(names) != list(range(len(names))):
        raise ProviderUnavailable("model class indices are not contiguous", reason="labels_missing")
    return names


def normalize_label(label: str) -> str:
    return " ".join(label.strip().lower().replace("_", " ").split())


def load_labels_file(path: Path) -> dict[int, str]:
    lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()]
    names = [normalize_label(ln) for ln in lines if ln and not ln.startswith("#")]
    if not names:
        raise ProviderUnavailable("labels file is empty", reason="labels_missing")
    return dict(enumerate(names))


# ----- detector -------------------------------------------------------------------------


class OnnxYoloDetector:
    name = "yolo-onnx"

    def __init__(
        self,
        model_path: str | Path,
        *,
        labels_path: str | Path | None = None,
        device: str = "cpu",
        score_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        max_detections: int = 100,
        intra_op_threads: int = 2,
    ) -> None:
        path = Path(model_path).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise ProviderUnavailable("YOLO ONNX model must be an existing absolute file (no downloads)", reason="model_files_missing")
        if path.suffix.lower() != ".onnx":
            raise ProviderUnavailable("YOLO model must be an .onnx file for this provider", reason="model_files_missing")
        if not 0.0 <= score_threshold <= 1.0 or not 0.0 <= iou_threshold <= 1.0:
            raise ValueError("thresholds must be in [0, 1]")
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise ProviderUnavailable("onnxruntime is not installed", reason="runtime_not_installed") from exc

        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, intra_op_threads)
        options.inter_op_num_threads = 1
        available = set(ort.get_available_providers())
        if device == "cuda":
            if "CUDAExecutionProvider" not in available:
                raise ProviderUnavailable("CUDA was requested but onnxruntime has no CUDA provider", reason="device_unavailable")
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        elif device == "cpu":
            providers = ["CPUExecutionProvider"]
        else:
            raise ProviderUnavailable(f"unsupported device '{device}'", reason="device_unavailable")
        try:
            self._session = ort.InferenceSession(str(path), sess_options=options, providers=providers)
        except Exception as exc:  # noqa: BLE001 - invalid/corrupt model file
            raise ProviderUnavailable("YOLO ONNX model could not be loaded", reason="model_load_failed") from exc

        meta = self._session.get_modelmeta().custom_metadata_map or {}
        self._interpolation = "linear" if meta.get("head") == "WorldDetect" else "nearest"
        if labels_path:
            lp = Path(labels_path).expanduser()
            if not lp.is_absolute() or not lp.is_file():
                raise ProviderUnavailable("labels path must be an existing absolute file", reason="labels_missing")
            self._names = load_labels_file(lp)
        elif "names" in meta:
            self._names = parse_names_metadata(meta["names"])
        else:
            raise ProviderUnavailable("model has no embedded labels; set a labels file", reason="labels_missing")

        inp = self._session.get_inputs()[0]
        self._input_name = inp.name
        shape = list(inp.shape)
        h = shape[2] if len(shape) == 4 and isinstance(shape[2], int) else 640
        w = shape[3] if len(shape) == 4 and isinstance(shape[3], int) else 640
        self._input_size = (int(w), int(h))
        self._score = score_threshold
        self._iou = iou_threshold
        self._max = max_detections
        self.labels = frozenset(self._names.values())
        version = meta.get("version") or meta.get("description") or ""
        self.model_version = f"{path.name}" + (f"@{version}" if version else "")
        self.device = device

    def detect(self, image: DecodedImage) -> list[RawDetection]:
        tensor, lb = letterbox(image, self._input_size, interpolation=self._interpolation)
        outputs = self._session.run(None, {self._input_name: tensor})
        boxes, scores, classes = decode_output(
            outputs[0],
            num_classes=len(self._names),
            score_threshold=self._score,
            iou_threshold=self._iou,
            max_detections=self._max,
        )
        boxes = unletterbox(boxes, lb)
        raw: list[RawDetection] = []
        for box, score, cls in zip(boxes, scores, classes):
            x0, y0, x1, y1 = (float(v) for v in box)
            if x1 - x0 < 1.0 or y1 - y0 < 1.0:
                continue  # degenerate after clipping: not a usable observation
            raw.append(
                RawDetection(
                    label=self._names[int(cls)],
                    confidence=float(min(1.0, max(0.0, score))),
                    box=(x0, y0, x1, y1),
                    normalized=False,
                )
            )
        return raw


def rotate_image(image: DecodedImage, quarter_turns: int) -> DecodedImage:
    """Counterclockwise image-plane rotation; this does not synthesize a 3D view."""
    np = _np()
    rgb = np.frombuffer(image.rgb, dtype=np.uint8).reshape(image.height, image.width, 3)
    rotated = np.ascontiguousarray(np.rot90(rgb, quarter_turns))
    return DecodedImage(rotated.shape[1], rotated.shape[0], rotated.tobytes())


def unrotate_box(box, width: int, height: int, quarter_turns: int):
    """Map pixel-edge xyxy coordinates from a CCW trial to the original image."""
    x0, y0, x1, y1 = box
    return (
        (x0, y0, x1, y1),
        (width-y1, x0, width-y0, x1),
        (width-x1, height-y1, width-x0, height-y0),
        (y0, height-x1, y1, height-x0),
    )[quarter_turns % 4]


class SelectiveRotationDetector:
    """Bounded, opt-in YOLO fallback; never fuse detections across trial images.

    Ordinary frames get one inference. Weak frames may get up to three rotated
    trials once per cooldown across all sessions sharing this detector. Select
    the trial with the strongest accepted detection; stop at 0.75 confidence.
    The existing per-class output thresholds and model scores are unchanged.
    """

    def __init__(self, detector, *, detection_config: DetectionConfig,
                 interval_seconds: float = 5.0, monotonic=time.monotonic,
                 retry_budget_seconds: float = 0.25, perf_counter=time.perf_counter):
        if interval_seconds <= 0 or retry_budget_seconds <= 0:
            raise ValueError("rotation retry interval and budget must be positive")
        self._detector = detector
        self._config = detection_config
        self._interval = interval_seconds
        self._clock = monotonic
        self._timer = perf_counter
        self._budget = retry_budget_seconds
        self._last_retry: float | None = None
        self._lock = threading.Lock()
        self.name, self.labels = detector.name, detector.labels
        self.model_version = detector.model_version + ":selective-rotation"

    def _confidence(self, detections):
        return max((d.confidence for d in detections
                    if d.confidence >= self._config.threshold_for(d.label)), default=0.0)

    def detect(self, image: DecodedImage) -> list[RawDetection]:
        best = self._detector.detect(image)
        confidence = self._confidence(best)
        if confidence >= 0.75:
            return best
        with self._lock:
            now = self._clock()
            if self._last_retry is not None and now-self._last_retry < self._interval:
                return best
            self._last_retry = now
        started = self._timer()
        for turns in (1, 2, 3):
            # Soft CPU budget: an in-flight ONNX call cannot be interrupted.
            # Always allow one retry; do not start more after 250 ms by default.
            if turns > 1 and self._timer()-started >= self._budget:
                break
            try:
                trial = self._detector.detect(rotate_image(image, turns))
            except Exception:  # noqa: BLE001 - optional retries cannot erase baseline evidence
                logger.warning("vision: rotated detector retry failed; retaining available result")
                break
            score = self._confidence(trial)
            if score > confidence:
                best = [RawDetection(d.label, d.confidence,
                        unrotate_box(d.box, image.width, image.height, turns), False)
                        for d in trial]
                confidence = score
            if confidence >= 0.75:
                break
        return best

    def close(self):
        close = getattr(self._detector, "close", None)
        if callable(close):
            close()
