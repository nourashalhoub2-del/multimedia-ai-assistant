"""Real model adapters (Ultralytics YOLO, PaddleOCR). NOT EXERCISED in this environment.

Neither ``ultralytics`` nor ``paddleocr`` is installed, and model weights are
not in the repository (AGENTS rule 7). These adapters:
  * import their runtime lazily, so the app never loads them unless selected;
  * require an EXISTING local model path, so nothing is downloaded implicitly
    (``ultralytics`` would otherwise fetch e.g. ``yolov8n.pt`` by name);
  * raise ``ProviderUnavailable`` when the runtime or files are missing;
  * return raw output only; ``providers.normalize_*`` validates it.

For CPU-only laptops prefer ``onnx_yolo.OnnxYoloDetector`` (no PyTorch).

PaddleOCR changed its API between 2.x (``ocr()`` -> nested lists) and 3.x
(``predict()`` -> result dicts with ``rec_texts`` / ``rec_scores`` /
``rec_polys``). For 3.x, unknown kwargs such as ``enable_mkldnn`` are forwarded
to PaddleX ``parse_common_args``; on CPU, ``enable_mkldnn=False`` sets
``PaddlePredictorOption.run_mode`` to ``paddle`` instead of MKL-DNN (needed on
PaddlePaddle 3.3.x). ``parse_paddle_output`` accepts both shapes and is
unit-tested on representative structures; the real engine is verified only by
the opt-in integration test.
"""

from __future__ import annotations


import logging
import re
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import ProviderUnavailable, RawDetection, RawOcrLine

logger = logging.getLogger(__name__)

_PADDLE_LANG = {"en": "en", "ar": "arabic"}


def _inference_model_name(model_dir: Path) -> str | None:
    """Read ``Global.model_name`` from a PaddleX inference directory (``inference.yml``)."""
    yml = model_dir / "inference.yml"
    if not yml.is_file():
        return None
    try:
        import yaml
    except ImportError as exc:
        raise ProviderUnavailable("PyYAML is not installed", reason="runtime_not_installed") from exc
    data = yaml.safe_load(yml.read_text(encoding="utf-8"))
    if not isinstance(data, Mapping):
        return None
    global_cfg = data.get("Global")
    if not isinstance(global_cfg, Mapping):
        return None
    name = global_cfg.get("model_name")
    return str(name) if isinstance(name, str) and name.strip() else None


def _require_file(path: str | Path, what: str) -> Path:
    resolved = Path(path).expanduser()
    if not resolved.is_absolute() or not resolved.exists():
        raise ProviderUnavailable(f"{what} must be an existing absolute local path (no downloads)", reason="model_files_missing")
    return resolved


def _to_array(image: DecodedImage):
    try:
        import numpy as np
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise ProviderUnavailable("numpy is not installed", reason="runtime_not_installed") from exc
    return np.frombuffer(image.rgb, dtype=np.uint8).reshape(image.height, image.width, 3)


class YoloDetector:
    name = "ultralytics-yolo"

    def __init__(self, model_path: str | Path, *, device: str = "cpu") -> None:
        path = _require_file(model_path, "YOLO model path")
        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise ProviderUnavailable("ultralytics is not installed", reason="runtime_not_installed") from exc
        self._model = YOLO(str(path))
        self._device = device
        self.model_version = path.name
        self.labels = frozenset(str(v).strip().lower() for v in self._model.names.values())

    def detect(self, image: DecodedImage) -> list[RawDetection]:
        results = self._model.predict(_to_array(image), device=self._device, verbose=False)
        raw: list[RawDetection] = []
        for result in results:
            names = result.names
            for box in result.boxes:
                x0, y0, x1, y1 = (float(v) for v in box.xyxy[0].tolist())
                raw.append(
                    RawDetection(
                        label=str(names[int(box.cls[0])]),
                        confidence=float(box.conf[0]),
                        box=(x0, y0, x1, y1),
                        normalized=False,
                    )
                )
        return raw


def _polygon_box(points: Any) -> tuple[float, float, float, float]:
    pts = points.tolist() if hasattr(points, "tolist") else points
    if not isinstance(pts, Iterable):
        raise ValueError("polygon is not iterable")
    pts = list(pts)
    if len(pts) == 4 and all(isinstance(v, (int, float)) for v in pts):
        x0, y0, x1, y1 = (float(v) for v in pts)  # already a box
        return x0, y0, x1, y1
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    if not xs:
        raise ValueError("empty polygon")
    return min(xs), min(ys), max(xs), max(ys)


def parse_paddle_output(output: Any, *, language: str) -> list[RawOcrLine]:
    """Normalise PaddleOCR 2.x or 3.x output into ``RawOcrLine`` (pixel boxes).

    Malformed entries are skipped, never guessed. Validation of the values
    (confidence range, box bounds) happens later in ``normalize_ocr``.
    """
    raw: list[RawOcrLine] = []
    for page in output or []:
        if page is None:
            continue
        mapping = page if isinstance(page, Mapping) else getattr(page, "json", None)
        if isinstance(mapping, Mapping) and "res" in mapping and isinstance(mapping["res"], Mapping):
            mapping = mapping["res"]
        if isinstance(mapping, Mapping) and "rec_texts" in mapping:
            # PaddleOCR 3.x result
            # Result fields may be NumPy arrays; their truth value is ambiguous
            # (and a single zero score must not mean "missing").
            texts = mapping.get("rec_texts")
            texts = list(texts) if texts is not None else []
            scores = mapping.get("rec_scores")
            scores = list(scores) if scores is not None else []
            polys = mapping.get("rec_polys")
            if polys is None:
                polys = mapping.get("rec_boxes")
            polys = list(polys) if polys is not None else []
            for text, score, poly in zip(texts, scores, polys):
                try:
                    box = _polygon_box(poly)
                    raw.append(RawOcrLine(str(text), float(score), box, False, language))
                except (TypeError, ValueError, IndexError):
                    continue
            continue
        # PaddleOCR 2.x: list of [points, (text, confidence)]
        for entry in page:
            try:
                points, (text, confidence) = entry
                box = _polygon_box(points)
                raw.append(RawOcrLine(str(text), float(confidence), box, False, language))
            except (TypeError, ValueError, IndexError):
                continue
    return raw


def _paddle_model_name(model_dir: Path) -> str:
    # PyYAML is already required by PaddleOCR 3.x. Keep it optional for the app.
    import yaml

    try:
        with (model_dir / "inference.yml").open(encoding="utf-8") as config_file:
            name = yaml.safe_load(config_file)["Global"]["model_name"]
    except (OSError, UnicodeError, yaml.YAMLError, KeyError, TypeError) as exc:
        raise ProviderUnavailable(
            "PaddleOCR local model needs a readable inference.yml with Global.model_name.",
            reason="model_load_failed",
        ) from exc
    if not isinstance(name, str) or not name.strip():
        raise ProviderUnavailable("PaddleOCR Global.model_name must be a nonempty string.", reason="model_load_failed")
    return name


class PaddleOcrEngine:
    name = "paddleocr"

    def __init__(
        self,
        *,
        language: str,
        det_model_dir: str,
        rec_model_dir: str,
        textline_orientation_model_dir: str | None = None,
        enable_mkldnn: bool = False,
        secondary_rec_model_dir: str | None = None,
        det_max_side: int | None = None,
    ) -> None:
        # Cap only the text DETECTOR's input (PaddleOCR 3 does not downscale by
        # default). Recognition crops still come from the full-resolution frame,
        # so text stays sharp while detection on a 720x960 frame drops from
        # ~2.8 s to ~1.5 s on the demo laptop (640 = the old 480x640 stream).
        self._det_kwargs: dict[str, Any] = (
            {"text_det_limit_type": "max", "text_det_limit_side_len": int(det_max_side)}
            if det_max_side else {}
        )
        if language not in _PADDLE_LANG:
            raise ProviderUnavailable(f"PaddleOCR language '{language}' is not configured", reason="language_unavailable")
        if secondary_rec_model_dir and language == "ar":
            # Anchor bilingual inference to the unchanged English pipeline in
            # either configuration; Arabic orientation needs a confidence retry.
            language = "en"
            rec_model_dir, secondary_rec_model_dir = secondary_rec_model_dir, rec_model_dir
        det = _require_file(det_model_dir, "PaddleOCR detection model dir")
        rec = _require_file(rec_model_dir, "PaddleOCR recognition model dir")
        ori: Path | None = None
        if textline_orientation_model_dir:
            ori = _require_file(textline_orientation_model_dir, "PaddleOCR text-line orientation model dir")
        det_name = _inference_model_name(det)
        rec_name = _inference_model_name(rec)
        ori_name = _inference_model_name(ori) if ori is not None else None
        try:
            import paddleocr
            from paddleocr import PaddleOCR
        except ImportError as exc:
            raise ProviderUnavailable("paddleocr is not installed", reason="runtime_not_installed") from exc
        major = str(getattr(paddleocr, "__version__", "2")).split(".", 1)[0]
        self._v3 = major.isdigit() and int(major) >= 3
        self._secondary = None
        self._secondary_language = "ar" if language == "en" else "en"
        if secondary_rec_model_dir:
            if not self._v3:
                raise ProviderUnavailable("Shared-detector bilingual OCR requires PaddleOCR 3.x", reason="language_unavailable")
            from paddleocr import TextRecognition

            secondary = _require_file(secondary_rec_model_dir, "PaddleOCR secondary recognition model dir")
            self._secondary = TextRecognition(
                model_name=_paddle_model_name(secondary), model_dir=str(secondary),
                device="cpu", enable_mkldnn=enable_mkldnn,
            )
        if self._v3:
            v3_kwargs: dict[str, Any] = {
                "text_detection_model_dir": str(det),
                "text_recognition_model_dir": str(rec),
                "use_textline_orientation": True,
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
                "enable_mkldnn": enable_mkldnn,
            }
            if det_name:
                v3_kwargs["text_detection_model_name"] = det_name
            if rec_name:
                v3_kwargs["text_recognition_model_name"] = rec_name
            if not (det_name and rec_name):
                v3_kwargs["lang"] = _PADDLE_LANG[language]
            if ori is not None:
                v3_kwargs["textline_orientation_model_dir"] = str(ori)
                if ori_name:
                    v3_kwargs["textline_orientation_model_name"] = ori_name
            self._engine = PaddleOCR(**v3_kwargs)
        else:
            self._engine = PaddleOCR(
                lang=_PADDLE_LANG[language],
                det_model_dir=str(det),
                rec_model_dir=str(rec),
                use_angle_cls=True,
                show_log=False,
            )
        self._language = language
        self.model_version = f"paddleocr-{getattr(paddleocr, '__version__', '?')}:{det.name}+{rec.name}"
        self.languages = frozenset({language})
        if self._secondary is not None:
            self.languages |= {self._secondary_language}
            self.model_version += f"+{secondary.name}:shared-detector"

    def warmup(self, image: DecodedImage) -> dict[str, float]:
        """Exercise detection + primary recognition and the AR recognizer even
        when a synthetic page happens to produce no text boxes."""
        bgr = _to_array(image)[:, :, ::-1].copy()
        started = time.perf_counter()
        if self._v3:
            list(self._engine.predict(bgr, **self._det_kwargs))
        else:
            self._engine.ocr(bgr, cls=True)
        timings = {self._language: (time.perf_counter() - started) * 1000}
        if self._secondary is not None:
            started = time.perf_counter()
            list(self._secondary.predict([bgr[150:235, 25:615].copy()], batch_size=1))
            timings[self._secondary_language] = (time.perf_counter() - started) * 1000
        for language, elapsed in timings.items():
            logger.info("vision_warmup_ocr language=%s elapsed_ms=%.2f", language, elapsed)
        return timings

    def read(self, image: DecodedImage, languages: frozenset[str]) -> list[RawOcrLine]:
        if languages - self.languages:
            raise ProviderUnavailable("requested OCR language is not loaded", reason="language_unavailable")
        # PaddleOCR expects BGR arrays (OpenCV convention).
        bgr = _to_array(image)[:, :, ::-1].copy()
        if self._secondary is not None:
            # Keep even English-unreadable regions for the Arabic recognizer.
            pages = list(self._engine.predict(bgr, text_rec_score_thresh=0.0, **self._det_kwargs))
            primary = parse_paddle_output(pages, language=self._language)
            crops, boxes = [], []
            for page in pages:
                mapping = page if isinstance(page, Mapping) else page.json
                mapping = mapping.get("res", mapping)
                polygons = mapping.get("rec_polys", [])
                angles = mapping.get("textline_orientation_angles", [-1] * len(polygons))
                for polygon, angle in zip(polygons, angles, strict=True):
                    crops.append(_recognition_crop(bgr, polygon, int(angle)))
                    boxes.append(_polygon_box(polygon))
            if not crops:
                return primary
            # Recognition only: no second detector or orientation network. Do not
            # route by English confidence: Arabic can score highly as Latin noise.
            try:
                results = self._secondary.predict(crops, batch_size=1)
            except Exception:  # noqa: BLE001 - preserve the working primary language
                logger.warning("vision: secondary recognition failed; using primary only")
                return primary
            secondary = []
            for result, box in zip(results, boxes, strict=True):
                mapping = result if isinstance(result, Mapping) else result.json
                mapping = mapping.get("res", mapping)
                # The Latin-trained orientation classifier can flip upright
                # Arabic. Retry only uncertain Arabic crops, never the detector.
                if self._secondary_language == "ar" and float(mapping["rec_score"]) < 0.8:
                    import numpy as np

                    try:
                        retry = self._secondary.predict(np.ascontiguousarray(np.rot90(crops[len(secondary)], 2)))[0]
                        retry = retry if isinstance(retry, Mapping) else retry.json
                        retry = retry.get("res", retry)
                        if float(retry["rec_score"]) > float(mapping["rec_score"]):
                            mapping = retry
                    except Exception:  # noqa: BLE001 - retain the first recognition
                        logger.warning("vision: secondary orientation retry failed")
                text = str(mapping["rec_text"])
                if self._secondary_language == "ar":
                    text = _logical_mixed_arabic(text)
                secondary.append(RawOcrLine(
                    text, float(mapping["rec_score"]), box,
                    False, self._secondary_language,
                ))
            return merge_bilingual_ocr(primary, secondary)
        if self._v3:
            output = self._engine.predict(bgr, **self._det_kwargs)
        else:
            output = self._engine.ocr(bgr, cls=True)
        return parse_paddle_output(output, language=self._language)

    def close(self) -> None:
        for model in (self._secondary, self._engine):
            close = getattr(model, "close", None)
            if callable(close):
                close()


def _recognition_crop(bgr, polygon, orientation: int):
    """Rectify a public OCR quadrilateral, matching Paddle's tall-line rotation.

    Keep Unicode text in logical order; image rotation never reverses strings.
    Orientation results are class indices (0=upright, 1=180 degrees), not degrees.
    """
    import cv2
    import numpy as np

    points = np.asarray(polygon, dtype=np.float32)
    if points.shape != (4, 2) or not np.isfinite(points).all():
        raise ValueError("OCR crop requires a finite quadrilateral")
    width = int(max(np.linalg.norm(points[0] - points[1]), np.linalg.norm(points[2] - points[3])))
    height = int(max(np.linalg.norm(points[0] - points[3]), np.linalg.norm(points[1] - points[2])))
    if width < 1 or height < 1:
        raise ValueError("OCR crop is empty")
    target = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    crop = cv2.warpPerspective(
        bgr, cv2.getPerspectiveTransform(points, target), (width, height),
        flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE,
    )
    if height / width >= 1.5:
        crop = np.rot90(crop)
    if orientation == 1:
        crop = np.rot90(crop, 2)
    return np.ascontiguousarray(crop)


_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")


def _logical_mixed_arabic(text: str) -> str:
    """PP-OCRv5 Arabic emits mixed script runs in image (left-to-right) order.

    Reverse run order for an Arabic paragraph, retaining logical Arabic letters
    and the order of every Latin word. Pure-language output is unchanged.
    Restrict this correction to letters/spaces: punctuation has ambiguous bidi
    semantics and cannot be reconstructed reliably from recognition alone.
    """
    if not (_ARABIC_SCRIPT.search(text) and re.search(r"[A-Za-z]", text)):
        return text
    if any(not (ch.isalpha() or ch.isspace()) for ch in text):
        return text
    runs = re.findall(r"[A-Za-z]+(?:\s+[A-Za-z]+)*|[\u0600-\u06ff]+(?:\s+[\u0600-\u06ff]+)*", text)
    if "".join(text.split()) != "".join("".join(runs).split()):
        return text
    return " ".join(reversed(runs))


def _box_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def merge_bilingual_ocr(
    primary: list[RawOcrLine], secondary: list[RawOcrLine], *, min_iou: float = 0.3
) -> list[RawOcrLine]:
    """Merge two recognisers' lines for the same image (e.g. English + Arabic).

    Lines that overlap are the same text read by both models. Prefer confident
    Arabic script from the Arabic model; otherwise retain the English model's
    reading (cross-model scores are not calibrated). Fall back to confidence
    when neither candidate meets that policy.
    Lines found by only one model are kept as they are.
    """
    merged: list[RawOcrLine] = []
    used: set[int] = set()
    for line in primary:
        best_index, best_iou = None, min_iou
        for index, other in enumerate(secondary):
            if index in used:
                continue
            iou = _box_iou(line.box, other.box)
            if iou >= best_iou:
                best_index, best_iou = index, iou
        if best_index is None:
            merged.append(line)
            continue
        used.add(best_index)
        other = secondary[best_index]
        arabic = next((candidate for candidate in (line, other)
                       if candidate.language == "ar" and _ARABIC_SCRIPT.search(candidate.text)
                       and candidate.confidence >= 0.5), None)
        english = next((candidate for candidate in (line, other)
                        if candidate.language == "en" and candidate.confidence >= 0.5), None)
        merged.append(arabic or english or (other if other.confidence > line.confidence else line))
    merged.extend(other for index, other in enumerate(secondary) if index not in used)
    merged.sort(key=lambda line: (line.box[1], line.box[0]))  # top-to-bottom reading order
    return merged


class BilingualOcrEngine:
    """Legacy two-pipeline helper; VisionRuntime uses PaddleOcrEngine's shared detector."""

    name = "paddleocr"

    def __init__(self, primary: Any, secondary: Any) -> None:
        self._primary = primary
        self._secondary = secondary
        self.languages = frozenset(primary.languages | secondary.languages)
        self.model_version = f"{primary.model_version}|{secondary.model_version}"

    def read(self, image: DecodedImage, languages: frozenset[str]) -> list[RawOcrLine]:
        if languages - self.languages:
            raise ProviderUnavailable("requested OCR language is not loaded", reason="language_unavailable")
        first = self._primary.read(image, self._primary.languages)
        try:
            second = self._secondary.read(image, self._secondary.languages)
        except Exception:  # noqa: BLE001 - the second language is best-effort
            logger.warning("vision: secondary OCR language failed; using primary only")
            return first
        return merge_bilingual_ocr(first, second)
