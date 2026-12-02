"""Build the vision pipeline from settings: startup validation + lazy model loading.

* ``validate_vision_config`` runs at startup and FAILS CLOSED when a provider is
  selected but its local model files are missing (clear error, no download).
* ``VisionRuntime`` loads models on first use (lazy), under a lock, once. A load
  failure is cached as ``unavailable`` with a reason code, so a broken model
  never crashes request handling and is reported honestly by ``status()``.
* With VISION_DETECTOR=none and VISION_OCR=none (defaults) the pipeline still
  decodes and measures quality, but produces NO evidence (nothing ran).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import timedelta
from functools import partial
from pathlib import Path

from app.config import Settings
from app.services.vision.embeddings import create_embedding_provider, validate_embedding_config
from app.services.vision.embeddings.protocol import EmbeddingProvider
from app.services.vision.image_validation import ImageLimits
from app.services.vision.pipeline import InferenceExecutor, VisionPipeline
from app.services.vision.preprocessing import PreprocessingUnavailable, UnavailableDecoder
from app.services.vision.providers import (
    DetectionConfig,
    OcrConfig,
    ProviderUnavailable,
    parse_class_thresholds,
)

logger = logging.getLogger(__name__)


class VisionConfigError(RuntimeError):
    pass


def _check_abs_file(value: str, var: str, *, directory: bool = False) -> None:
    if not value.strip():
        raise VisionConfigError(f"{var} is required for the selected vision provider.")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise VisionConfigError(f"{var} must be an absolute local path (nothing is downloaded).")
    if directory and not path.is_dir():
        raise VisionConfigError(f"{var} does not point to an existing directory.")
    if not directory and not path.is_file():
        raise VisionConfigError(f"{var} does not point to an existing file.")


def validate_vision_config(settings: Settings) -> None:
    if settings.embedding_provider.strip().lower() != "none":
        problems = validate_embedding_config(settings)
        if problems:
            raise VisionConfigError("; ".join(problems))
    if settings.vision_detector != "none":
        _check_abs_file(settings.vision_detector_model_path, "VISION_DETECTOR_MODEL_PATH")
        if settings.vision_detector == "yolo_onnx" and not settings.vision_detector_model_path.lower().endswith(".onnx"):
            raise VisionConfigError("VISION_DETECTOR=yolo_onnx needs an .onnx model file.")
        if settings.vision_detector_labels_path:
            _check_abs_file(settings.vision_detector_labels_path, "VISION_DETECTOR_LABELS_PATH")
    if settings.vision_ocr != "none":
        _check_abs_file(settings.vision_ocr_det_model_dir, "VISION_OCR_DET_MODEL_DIR", directory=True)
        _check_abs_file(settings.vision_ocr_rec_model_dir, "VISION_OCR_REC_MODEL_DIR", directory=True)
        if settings.vision_ocr_secondary_rec_model_dir:
            _check_abs_file(settings.vision_ocr_secondary_rec_model_dir, "VISION_OCR_SECONDARY_REC_MODEL_DIR", directory=True)
        if settings.vision_ocr_textline_orientation_model_dir:
            _check_abs_file(
                settings.vision_ocr_textline_orientation_model_dir,
                "VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR",
                directory=True,
            )


@dataclass(frozen=True)
class ComponentStatus:
    configured: str
    state: str  # "not_configured" | "not_loaded" | "ready" | "unavailable"
    model_version: str | None = None
    reason: str | None = None


def _reason(exc: Exception) -> str:
    reason = getattr(exc, "reason", None)
    return reason if isinstance(reason, str) and reason else "model_load_failed"


class LatencyStats:
    """Content-free per-step latency aggregates (count, mean, max, last) in ms."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: dict[str, list[float]] = {}  # step -> [count, total, max, last]

    def add(self, timings: dict[str, float]) -> None:
        with self._lock:
            for step, ms in timings.items():
                if ms is None or ms < 0:
                    continue
                c = self._data.setdefault(step, [0, 0.0, 0.0, 0.0])
                c[0] += 1
                c[1] += ms
                c[2] = max(c[2], ms)
                c[3] = ms

    def snapshot(self) -> dict[str, dict[str, float]]:
        with self._lock:
            return {
                step: {"count": c[0], "mean_ms": round(c[1] / c[0], 2), "max_ms": round(c[2], 2), "last_ms": round(c[3], 2)}
                for step, c in self._data.items() if c[0]
            }


class VisionRuntime:
    def __init__(self, settings: Settings, *, monotonic=time.monotonic, reload_cooldown_seconds: float | None = None) -> None:
        self._settings = settings
        self._lock = threading.Lock()
        self._pipeline: VisionPipeline | None = None
        self._monotonic = monotonic
        self._cooldown = (
            settings.vision_reload_cooldown_seconds if reload_cooldown_seconds is None else reload_cooldown_seconds
        )
        self._built_at: float | None = None
        self.builds = 0
        self.latency = LatencyStats()
        self._detector_status = ComponentStatus(
            settings.vision_detector, "not_configured" if settings.vision_detector == "none" else "not_loaded"
        )
        self._ocr_status = ComponentStatus(
            settings.vision_ocr, "not_configured" if settings.vision_ocr == "none" else "not_loaded"
        )
        self._embedding_status = ComponentStatus(
            settings.embedding_provider,
            "not_configured" if settings.embedding_provider == "none" else "not_loaded",
        )
        self._decoder_status = ComponentStatus("pillow", "not_loaded")
        self._executor = InferenceExecutor(max_workers=settings.frame_max_concurrent)
        self._live_executor = InferenceExecutor(max_workers=1) if (
            settings.livekit_frame_sampler_enabled and settings.vision_detector == "yolo_onnx"
            and settings.vision_device == "cpu"
        ) else None

    @property
    def limits(self) -> ImageLimits:
        s = self._settings
        return ImageLimits(
            max_bytes=s.frame_max_bytes,
            max_width=s.frame_max_dimension,
            max_height=s.frame_max_dimension,
            max_age=timedelta(seconds=s.frame_max_age_seconds),
        )

    def _detection_config(self) -> DetectionConfig:
        s = self._settings
        return DetectionConfig(
            min_confidence=s.vision_detection_min_confidence,
            class_min_confidence=parse_class_thresholds(s.vision_detection_class_min_confidence),
        )

    def pipeline(self) -> VisionPipeline:
        """Build once (lazily, under a lock). If a configured provider failed to
        load, retry at most once per cooldown so a model added later is picked
        up without a restart, and a broken one is not reloaded on every frame."""
        with self._lock:
            now = self._monotonic()
            if self._pipeline is not None and self._degraded() and self._built_at is not None \
                    and now - self._built_at >= self._cooldown:
                self._close_providers(self._pipeline)
                self._pipeline = None
            if self._pipeline is None:
                self._pipeline = self._build()
                self._built_at = now
                self.builds += 1
            return self._pipeline

    def _degraded(self) -> bool:
        return any(
            c.state == "unavailable"
            for c in (self._detector_status, self._ocr_status, self._embedding_status, self._decoder_status)
        )

    @staticmethod
    def _close_providers(pipeline: VisionPipeline) -> None:
        for provider in (pipeline.detector, pipeline.ocr, pipeline.embedder):
            close = getattr(provider, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # noqa: BLE001
                    logger.warning("vision: provider close failed")

    def status(self) -> dict[str, ComponentStatus]:
        with self._lock:
            return {
                "decoder": self._decoder_status,
                "detector": self._detector_status,
                "ocr": self._ocr_status,
                "embedding": self._embedding_status,
            }

    def shutdown(self) -> None:
        with self._lock:
            if self._pipeline is not None:
                self._close_providers(self._pipeline)
                self._pipeline = None
        self._executor.shutdown()
        if self._live_executor is not None:
            self._live_executor.shutdown()

    def warmup(self) -> dict[str, float]:
        """Real local inference before readiness; synthetic pixels never enter a session."""
        from app.services.vision.warmup import warmup_pipeline
        started = time.perf_counter()
        pipeline = self.pipeline()
        loaded_ms = round((time.perf_counter() - started) * 1000, 2)
        logger.warning("vision_warmup_complete stage=model_load elapsed_ms=%.2f", loaded_ms)
        timings = warmup_pipeline(pipeline)
        timings["model_load"] = loaded_ms
        timings["total"] = round((time.perf_counter() - started) * 1000, 2)
        logger.warning("vision_warmup_complete stage=total elapsed_ms=%.2f", timings["total"])
        return timings

    # ----- construction -------------------------------------------------------------

    def _build(self) -> VisionPipeline:
        s = self._settings
        decoder, quality_fn = self._load_decoder()
        detector = self._load_detector()
        ocr = self._load_ocr()
        embedder = self._load_embedder()
        return VisionPipeline(
            detector=detector,
            ocr=ocr,
            embedder=embedder,
            embedding_dimensions=s.embedding_dimensions,
            decoder=decoder,
            limits=self.limits,
            detection_config=self._detection_config(),
            ocr_config=OcrConfig(
                min_confidence=s.vision_ocr_min_confidence,
                languages=ocr.languages if ocr is not None else frozenset({s.vision_ocr_language}),
            ),
            max_side=s.vision_max_side,
            step_timeout_seconds=s.vision_step_timeout_seconds,
            ocr_frame_timeout_seconds=s.vision_ocr_frame_timeout_seconds,
            live_detection_executor=self._live_executor,
            ocr_first_call_timeout_seconds=s.vision_ocr_first_call_timeout_seconds,
            executor=self._executor,
            quality_fn=quality_fn,
            enhancer=self._load_enhancer(),
        )

    def _load_enhancer(self):
        if not getattr(self._settings, "image_enhancement_enabled", False):
            return None
        try:
            from app.services.vision.enhancement import ImageEnhancer
        except ImportError:  # numpy missing: analyse original frames
            return None
        return ImageEnhancer()

    def _load_decoder(self):
        try:
            from app.services.vision.decoder import PillowDecoder, frame_quality

            decoder = PillowDecoder(max_pixels=self.limits.max_pixels)
            self._decoder_status = ComponentStatus("pillow", "ready", decoder.version)
            return decoder, partial(frame_quality,
                mild_blur_tolerance=self._settings.vision_mild_blur_tolerance_enabled,
                blur_min_sharpness=self._settings.vision_blur_min_sharpness)
        except (ImportError, PreprocessingUnavailable):
            self._decoder_status = ComponentStatus("pillow", "unavailable", reason="runtime_not_installed")
            return UnavailableDecoder(), None

    def _load_detector(self):
        s = self._settings
        if s.vision_detector == "none":
            return None
        try:
            if s.vision_detector == "yolo_onnx":
                from app.services.vision.onnx_yolo import OnnxYoloDetector

                detector = OnnxYoloDetector(
                    s.vision_detector_model_path,
                    labels_path=s.vision_detector_labels_path or None,
                    device=s.vision_device,
                    score_threshold=min(0.25, self._detection_config().lowest_threshold),
                    iou_threshold=s.vision_detection_iou,
                    intra_op_threads=s.vision_threads,
                )
                if s.vision_rotation_retry_enabled:
                    from app.services.vision.onnx_yolo import SelectiveRotationDetector

                    detector = SelectiveRotationDetector(
                        detector, detection_config=self._detection_config(),
                        interval_seconds=s.vision_rotation_retry_interval_ms / 1000,
                    )
            else:
                from app.services.vision.adapters import YoloDetector

                detector = YoloDetector(s.vision_detector_model_path, device=s.vision_device)
        except (ProviderUnavailable, ValueError) as exc:
            self._detector_status = ComponentStatus(s.vision_detector, "unavailable", reason=_reason(exc))
            logger.error("vision: detector unavailable (%s)", self._detector_status.reason)
            return None
        self._detector_status = ComponentStatus(s.vision_detector, "ready", detector.model_version)
        return detector

    def _load_ocr(self):
        s = self._settings
        if s.vision_ocr == "none":
            return None
        try:
            from app.services.vision.adapters import PaddleOcrEngine

            engine_factory = PaddleOcrEngine
            if s.livekit_frame_sampler_enabled and s.vision_ocr_process_enabled:
                from app.services.vision.ocr_process import ProcessOcrEngine
                engine_factory = partial(ProcessOcrEngine, frame_timeout=s.vision_ocr_frame_timeout_seconds)
            ocr = engine_factory(
                language=s.vision_ocr_language,
                det_model_dir=s.vision_ocr_det_model_dir,
                rec_model_dir=s.vision_ocr_rec_model_dir,
                textline_orientation_model_dir=s.vision_ocr_textline_orientation_model_dir or None,
                enable_mkldnn=s.vision_ocr_enable_mkldnn,
                secondary_rec_model_dir=s.vision_ocr_secondary_rec_model_dir.strip() or None,
                det_max_side=s.vision_ocr_det_max_side or None,
            )
        except (ProviderUnavailable, ValueError) as exc:
            self._ocr_status = ComponentStatus(s.vision_ocr, "unavailable", reason=_reason(exc))
            logger.error("vision: OCR unavailable (%s)", self._ocr_status.reason)
            return None
        self._ocr_status = ComponentStatus(s.vision_ocr, "ready", ocr.model_version)
        return ocr

    def _load_embedder(self) -> EmbeddingProvider | None:
        s = self._settings
        if s.embedding_provider.strip().lower() == "none":
            return None
        try:
            embedder = create_embedding_provider(s)
        except Exception as exc:
            self._embedding_status = ComponentStatus(
                s.embedding_provider, "unavailable", reason=_reason(exc)
            )
            logger.error("vision: embedding unavailable (%s)", self._embedding_status.reason)
            return None
        if embedder is None:
            return None
        self._embedding_status = ComponentStatus(
            s.embedding_provider, "ready", embedder.model_version
        )
        return embedder
