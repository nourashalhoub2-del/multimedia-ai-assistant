"""Object-detection and OCR provider contracts + strict output validation.

Raw model output is untrusted. ``normalize_detections`` / ``normalize_ocr``
turn it into the shared evidence schema (``ObjectDetection`` / ``OcrLine``):

  * coordinates: pixel or normalised boxes are converted to normalised [0, 1];
    tiny overshoot (<= 2 %) from model rounding is clamped, anything else is
    rejected as invalid output, never "repaired" into a plausible box;
  * confidence must be a finite number in [0, 1];
  * labels must belong to the provider's declared label set: a model can never
    introduce a label it was not built with (no invented objects);
  * results below the configured threshold are dropped, and the count is
    bounded;
  * OCR text is normalised (Unicode NFC, control characters removed, whitespace
    collapsed, length capped). Empty text is dropped rather than guessed, and a
    language outside the supported set is an explicit error.

Providers report ``ProviderUnavailable`` when their runtime or local model files
are missing. Nothing is downloaded implicitly.
"""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from app.schemas.evidence import BoundingBox, ObjectDetection, OcrLine
from app.services.vision.preprocessing import DecodedImage

SUPPORTED_OCR_LANGUAGES = frozenset({"en", "ar"})
_CLAMP_TOLERANCE = 0.02


ProviderReason = str  # runtime_not_installed | model_files_missing | model_load_failed | labels_missing | device_unavailable | language_unavailable | unavailable


class ProviderUnavailable(RuntimeError):
    """The provider runtime or its local model assets are not available.

    ``reason`` is a stable, path-free code safe to expose (capabilities endpoint);
    the message is for logs and never includes file paths.
    """

    def __init__(self, message: str = "provider unavailable", *, reason: ProviderReason = "unavailable") -> None:
        self.reason = reason
        super().__init__(message)


class InvalidProviderOutput(ValueError):
    """The provider returned output that violates the evidence contract."""


class UnsupportedOcrLanguage(ValueError):
    pass


@dataclass(frozen=True)
class RawDetection:
    label: str
    confidence: float
    box: tuple[float, float, float, float]  # x_min, y_min, x_max, y_max
    normalized: bool = False


@dataclass(frozen=True)
class RawOcrLine:
    text: str
    confidence: float
    box: tuple[float, float, float, float]
    normalized: bool = False
    language: str | None = None


@dataclass(frozen=True)
class DetectionConfig:
    min_confidence: float = 0.35
    max_detections: int = 50
    # Optional per-label overrides, e.g. (("door", 0.2),). Open-vocabulary detectors
    # (YOLO-World) score hard classes such as a white door on a white wall lower.
    class_min_confidence: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        if not 0.0 <= self.min_confidence <= 1.0 or self.max_detections < 1:
            raise ValueError("invalid detection config")
        for label, value in self.class_min_confidence:
            if not label or not 0.0 <= value <= 1.0:
                raise ValueError("invalid per-class detection threshold")

    def threshold_for(self, label: str) -> float:
        for name, value in self.class_min_confidence:
            if name == label:
                return value
        return self.min_confidence

    @property
    def lowest_threshold(self) -> float:
        return min([self.min_confidence, *(v for _, v in self.class_min_confidence)])


def parse_class_thresholds(spec: str) -> tuple[tuple[str, float], ...]:
    """Parse "door:0.2, closed door:0.2" into (("door", 0.2), ("closed door", 0.2))."""
    pairs: list[tuple[str, float]] = []
    for part in (spec or "").split(","):
        if not part.strip():
            continue
        label, sep, value = part.rpartition(":")
        if not sep or not label.strip():
            raise ValueError(f"invalid per-class threshold entry: {part!r}")
        pairs.append((label.strip().lower(), float(value)))
    return tuple(pairs)


@dataclass(frozen=True)
class OcrConfig:
    min_confidence: float = 0.5
    max_lines: int = 100
    max_line_chars: int = 300
    languages: frozenset[str] = field(default_factory=lambda: frozenset({"en"}))

    def __post_init__(self) -> None:
        unsupported = set(self.languages) - SUPPORTED_OCR_LANGUAGES
        if unsupported or not self.languages:
            raise UnsupportedOcrLanguage(f"unsupported OCR languages: {sorted(unsupported)}")
        if not 0.0 <= self.min_confidence <= 1.0 or self.max_lines < 1 or self.max_line_chars < 1:
            raise ValueError("invalid OCR config")


class ObjectDetector(Protocol):
    name: str
    model_version: str
    labels: frozenset[str]

    def detect(self, image: DecodedImage) -> list[RawDetection]: ...


class OcrEngine(Protocol):
    name: str
    model_version: str
    languages: frozenset[str]

    def read(self, image: DecodedImage, languages: frozenset[str]) -> list[RawOcrLine]: ...


# ----- normalisation --------------------------------------------------------------


def _finite_unit(value: float, what: str) -> float:
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise InvalidProviderOutput(f"{what} is not a finite number")
    if not 0.0 <= value <= 1.0:
        raise InvalidProviderOutput(f"{what} is outside [0, 1]")
    return float(value)


def normalize_box(
    box: Sequence[float], *, normalized: bool, width: int, height: int
) -> BoundingBox:
    if len(box) != 4:
        raise InvalidProviderOutput("bounding box must have 4 values")
    values = []
    for v in box:
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
            raise InvalidProviderOutput("bounding box has a non-finite value")
        values.append(float(v))
    x0, y0, x1, y1 = values
    if not normalized:
        if width <= 0 or height <= 0:
            raise InvalidProviderOutput("image size is required for pixel boxes")
        x0, x1 = x0 / width, x1 / width
        y0, y1 = y0 / height, y1 / height
    clamped = []
    for v in (x0, y0, x1, y1):
        if v < -_CLAMP_TOLERANCE or v > 1.0 + _CLAMP_TOLERANCE:
            raise InvalidProviderOutput("bounding box lies outside the image")
        clamped.append(min(1.0, max(0.0, v)))
    x0, y0, x1, y1 = clamped
    if x0 >= x1 or y0 >= y1:
        raise InvalidProviderOutput("bounding box is empty or inverted")
    return BoundingBox(x_min=x0, y_min=y0, x_max=x1, y_max=y1)


def normalize_detections(
    raw: Iterable[RawDetection],
    *,
    allowed_labels: frozenset[str],
    width: int,
    height: int,
    config: DetectionConfig = DetectionConfig(),
) -> list[ObjectDetection]:
    if not allowed_labels:
        raise InvalidProviderOutput("detector declares no labels")
    results: list[ObjectDetection] = []
    for item in raw:
        label = item.label.strip().lower() if isinstance(item.label, str) else ""
        if label not in allowed_labels:
            raise InvalidProviderOutput("detector returned a label outside its label set")
        confidence = _finite_unit(item.confidence, "confidence")
        bbox = normalize_box(item.box, normalized=item.normalized, width=width, height=height)
        if confidence < config.threshold_for(label):
            continue
        results.append(ObjectDetection(label=label, confidence=confidence, bbox=bbox))
    results.sort(key=lambda d: (-d.confidence, d.label, d.bbox.x_min, d.bbox.y_min))
    return results[: config.max_detections]


def normalize_text(text: str, *, max_chars: int) -> str:
    if not isinstance(text, str):
        raise InvalidProviderOutput("OCR text is not a string")
    text = unicodedata.normalize("NFC", text)
    cleaned = "".join(
        " " if unicodedata.category(ch) in ("Cc", "Zl", "Zp") else ch
        for ch in text
        if unicodedata.category(ch) != "Cf" or ch in ("‌", "‍")  # keep ZWNJ/ZWJ (Arabic)
    )
    collapsed = " ".join(cleaned.split())
    return collapsed[:max_chars].rstrip()


def normalize_ocr(
    raw: Iterable[RawOcrLine],
    *,
    width: int,
    height: int,
    config: OcrConfig = OcrConfig(),
) -> list[OcrLine]:
    results: list[OcrLine] = []
    for item in raw:
        confidence = _finite_unit(item.confidence, "OCR confidence")
        bbox = normalize_box(item.box, normalized=item.normalized, width=width, height=height)
        language = item.language.strip().lower() if item.language else None
        if language is not None and language not in config.languages:
            raise UnsupportedOcrLanguage(f"OCR returned unsupported language '{language}'")
        text = normalize_text(item.text, max_chars=config.max_line_chars)
        if not text or confidence < config.min_confidence:
            continue  # unreadable/low-confidence text is dropped, never guessed
        results.append(OcrLine(text=text, confidence=confidence, language=language, bbox=bbox))
    return reading_order(results)[: config.max_lines]


def _is_rtl_char(ch: str) -> bool:
    return unicodedata.bidirectional(ch) in ("R", "AL")


def is_rtl_text(text: str) -> bool:
    """True when most strongly-directional characters are right-to-left (Arabic, Hebrew)."""
    rtl = ltr = 0
    for ch in text:
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"):
            rtl += 1
        elif bidi == "L":
            ltr += 1
    return rtl > ltr


def reading_order(lines: Sequence[OcrLine]) -> list[OcrLine]:
    """Order OCR lines as a reader would: rows top-to-bottom, then within a row
    left-to-right, or right-to-left when the row's text is mainly RTL.

    Two lines share a row when their vertical overlap is at least half the
    smaller line's height. This keeps side-by-side sign fragments together even
    when their top edges differ slightly.
    """
    remaining = sorted(lines, key=lambda ln: ((ln.bbox.y_min + ln.bbox.y_max) / 2, ln.bbox.x_min))
    rows: list[list[OcrLine]] = []
    for line in remaining:
        placed = False
        for row in rows:
            top = min(r.bbox.y_min for r in row)
            bottom = max(r.bbox.y_max for r in row)
            overlap = min(bottom, line.bbox.y_max) - max(top, line.bbox.y_min)
            height = min(line.bbox.y_max - line.bbox.y_min, bottom - top)
            if height > 0 and overlap >= 0.5 * height:
                row.append(line)
                placed = True
                break
        if not placed:
            rows.append([line])
    ordered: list[OcrLine] = []
    for row in rows:
        rtl = is_rtl_text(" ".join(r.text for r in row))
        if rtl:
            row.sort(key=lambda r: (-r.bbox.x_max, r.bbox.y_min))
        else:
            row.sort(key=lambda r: (r.bbox.x_min, r.bbox.y_min))
        ordered.extend(row)
    return ordered
