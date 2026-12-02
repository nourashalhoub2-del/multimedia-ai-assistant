"""Vision pipeline: validate -> plan -> decode -> detect/OCR -> normalised evidence.

Library-level. The only HTTP entry point is the owner-only, disabled-by-default
``POST /sessions/{id}/frames`` route (app/api/v1/frame_ingest.py).

Guarantees:
  * consent is checked first: no camera consent, ended session, or
    ``media_persistence`` requested -> refused before the bytes are inspected;
  * the frame is validated (format, size, pixels, integrity, timestamp) before
    any decoder or model sees it;
  * raw bytes and decoded pixels never leave this call: ``storage_ref`` is
    always None (no raw-frame persistence by default);
  * per-step provenance records whether detection/OCR actually ran, so 'not
    observed' is never reported as 'nothing there';
  * when no decoder is available the pipeline returns ``status="unavailable"``
    with NO evidence object, rather than empty evidence;
  * each inference step can be bounded by a timeout (``InferenceExecutor``);
    a timed-out step is recorded as ``failed`` with ``issue="timeout"``;
  * ``should_continue`` is checked between stages, so a consent withdrawal
    during processing stops further work (``ProcessingCancelled``).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from app.core.datetime_utils import utc_now
from app.schemas.evidence import (
    AnalysisRun,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
)
from app.schemas.sessions import ConsentRecord
from app.services.inference_gate import InferenceBusy, heavy_inference
from app.services.vision.image_validation import (
    ImageLimits,
    ImageValidationError,
    validate_capture_time,
    validate_image,
)
from app.services.vision.preprocessing import (
    DecodedImage,
    ImageDecoder,
    PreprocessingUnavailable,
    UnavailableDecoder,
    plan_preprocessing,
)
from app.services.vision.embeddings.protocol import EmbeddingProvider
from app.services.vision.embeddings.protocol import EmbeddingUnavailable
from app.services.vision.embeddings.validation import InvalidEmbeddingVector
from app.services.vision.providers import (
    DetectionConfig,
    InvalidProviderOutput,
    ObjectDetector,
    OcrConfig,
    OcrEngine,
    ProviderUnavailable,
    UnsupportedOcrLanguage,
    normalize_detections,
    normalize_ocr,
)

logger = logging.getLogger(__name__)

PIPELINE_VERSION = "vision-pipeline/0.3"
PipelineStatus = Literal["complete", "partial", "unavailable"]


class ConsentRequired(PermissionError):
    """Frame refused: camera consent missing/withdrawn or session not active."""


class ProcessingCancelled(RuntimeError):
    """``should_continue`` returned False between stages (e.g. consent withdrawn)."""


class StepTimeout(TimeoutError):
    pass


@dataclass(frozen=True)
class VisionResult:
    status: PipelineStatus
    evidence: FrameEvidence | None
    issues: tuple[str, ...] = field(default_factory=tuple)
    quality_issues: tuple[str, ...] = field(default_factory=tuple)
    timings_ms: dict[str, float] = field(default_factory=dict)
    # Ephemeral RGB preview for session-local VLM (never persisted on evidence).
    preview_rgb: tuple[bytes, int, int] | None = None


class InferenceExecutor:
    """Bounded worker pool that enforces per-call timeouts.

    Python threads cannot be killed: on timeout the result is discarded and the
    worker finishes in the background. ``max_workers`` therefore bounds how many
    runaway inferences can exist at once. Saturated callers are refused rather
    than leaving unbounded work queued after their deadlines.
    """

    def __init__(self, *, max_workers: int = 2) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="vision")
        self._slots = threading.BoundedSemaphore(max_workers)

    def run(self, fn: Callable[..., Any], *args: Any, timeout: float | None,
            wait_for_slot: bool = False) -> Any:
        if timeout is None:
            return fn(*args)
        started = time.monotonic()
        # Background work is refused when saturated; an explicit user request
        # (Read text) waits for a slot within its own deadline instead.
        if not (self._slots.acquire(timeout=timeout) if wait_for_slot else self._slots.acquire(blocking=False)):
            raise StepTimeout()
        timeout = max(0.0, timeout - (time.monotonic() - started))
        try:
            from contextvars import copy_context
            future = self._pool.submit(copy_context().run, fn, *args)
        except Exception:
            self._slots.release()
            raise
        future.add_done_callback(lambda _: self._slots.release())
        try:
            return future.result(timeout=timeout)
        except FutureTimeout as exc:
            future.cancel()
            raise StepTimeout() from exc

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


def _ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000.0, 2)


@dataclass
class VisionPipeline:
    detector: ObjectDetector | None = None
    ocr: OcrEngine | None = None
    decoder: ImageDecoder = field(default_factory=UnavailableDecoder)
    limits: ImageLimits = field(default_factory=ImageLimits)
    detection_config: DetectionConfig = field(default_factory=DetectionConfig)
    ocr_config: OcrConfig = field(default_factory=OcrConfig)
    max_side: int = 1280
    clock: Callable[[], datetime] = utc_now
    # Per-step inference timeout in seconds (None = run inline, no timeout).
    step_timeout_seconds: float | None = None
    ocr_frame_timeout_seconds: float | None = None
    live_detection_executor: InferenceExecutor | None = None
    _detector_lock: Any = field(default_factory=threading.Lock, repr=False)
    executor: InferenceExecutor | None = None
    quality_fn: Callable[[DecodedImage], Any] | None = None
    embedder: EmbeddingProvider | None = None
    embedding_dimensions: int = 512
    ocr_first_call_timeout_seconds: float | None = None
    # Bonus 2: optional ImageEnhancer (IMAGE_ENHANCEMENT_ENABLED). Enhanced copy feeds
    # detection/OCR only; embeddings and previews keep the original frame.
    enhancer: Any | None = None
    _ocr_first_call_pending: bool = field(default=True, init=False, repr=False)
    _ocr_first_call_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    @property
    def detector_ready(self) -> bool:
        return self.detector is not None

    @property
    def ocr_ready(self) -> bool:
        return self.ocr is not None

    @property
    def embedder_ready(self) -> bool:
        return self.embedder is not None

    def process_frame(
        self,
        *,
        session_id: UUID,
        consent: ConsentRecord,
        session_active: bool,
        captured_at: datetime,
        image_bytes: bytes,
        declared_mime: str | None = None,
        should_continue: Callable[[], bool] | None = None,
        run_ocr: bool = True,
        preview_only: bool = False,
        on_current_frame: Callable[[VisionResult], None] | None = None,
    ) -> VisionResult:
        if not session_active:
            raise ConsentRequired("Session is not active.")
        if not consent.camera:
            raise ConsentRequired("Camera consent is required to analyse frames.")
        if consent.media_persistence:
            # Contract: media persistence is not offered; never analyse under it.
            raise ConsentRequired("Media persistence is not supported.")

        def checkpoint() -> None:
            if should_continue is not None and not should_continue():
                raise ProcessingCancelled("frame processing cancelled")

        timings: dict[str, float] = {}
        validate_capture_time(captured_at, now=self.clock(), limits=self.limits)
        image = validate_image(image_bytes, limits=self.limits, declared_mime=declared_mime)
        plan = plan_preprocessing(image, max_side=self.max_side)

        started = time.perf_counter()
        try:
            decoded = self.decoder.decode(image_bytes, plan)
        except PreprocessingUnavailable:
            return VisionResult("unavailable", None, ("decoder_unavailable",))
        timings["decode"] = _ms(started)
        if (decoded.width, decoded.height) != plan.target_size:
            raise InvalidProviderOutput("decoder output size does not match the plan")

        quality = self.quality_fn(decoded) if self.quality_fn is not None else None
        quality_issues = tuple(quality.issues) if quality is not None else ()
        checkpoint()

        frame_id = uuid4()
        pending = AnalysisRun(provider="none", status="skipped", issue="analysis_pending")
        evidence = FrameEvidence(
            frame_id=frame_id, session_id=session_id, captured_at=captured_at,
            quality_score=quality.score if quality is not None else None,
            provenance=EvidenceProvenance(
                pipeline_version=PIPELINE_VERSION, processed_width=decoded.width,
                processed_height=decoded.height, detection=pending, ocr=pending,
                embedding=pending, quality_issues=list(quality_issues),
                sharpness=getattr(quality, "sharpness", None),
                decoder=getattr(self.decoder, "version", None) or getattr(self.decoder, "name", None),
            ),
        )

        def publish() -> VisionResult:
            checkpoint()
            partial = VisionResult("partial", evidence, (), quality_issues, dict(timings),
                                   (decoded.rgb, decoded.width, decoded.height))
            if on_current_frame is not None:
                on_current_frame(partial)
            return partial

        if preview_only:
            if self.live_detection_executor is not None:
                issues: list[str] = []
                detections, run = self._detect(decoded, issues, live=True)
                timings["detection"] = run.latency_ms or 0.0
                evidence = evidence.model_copy(update={
                    "detections": detections,
                    "provenance": evidence.provenance.model_copy(update={"detection": run}),
                })
            return publish()  # live boxes only; OCR/CLIP use the retained-frame worker
        if on_current_frame is not None:
            publish()

        analysis_image, enhancement = self._enhance(decoded, quality_issues, timings)
        evidence = evidence.model_copy(update={
            "provenance": evidence.provenance.model_copy(update={"enhancement": enhancement}),
        })
        checkpoint()

        issues: list[str] = []
        detections, detection_run = self._detect(analysis_image, issues)
        timings["detection"] = detection_run.latency_ms or 0.0
        checkpoint()
        evidence = evidence.model_copy(update={
            "detections": detections,
            "provenance": evidence.provenance.model_copy(update={"detection": detection_run}),
        })
        if on_current_frame is not None:
            publish()
        if run_ocr:
            ocr_lines, ocr_run = self._read(analysis_image, issues, frame_budget=True)
        else:
            ocr_lines = []
            ocr_run = AnalysisRun(
                provider=self.ocr.name if self.ocr is not None else "none",
                model_version=self.ocr.model_version if self.ocr is not None else None,
                status="skipped",
                issue="cadence_5s",
            )
        timings["ocr"] = ocr_run.latency_ms or 0.0
        checkpoint()
        evidence = evidence.model_copy(update={
            "ocr_lines": ocr_lines,
            "provenance": evidence.provenance.model_copy(update={"ocr": ocr_run}),
        })
        if on_current_frame is not None:
            publish()  # current answers do not depend on CLIP or database writes
        clip_embedding, embedding_run = self._embed(decoded, issues)
        timings["embedding"] = embedding_run.latency_ms or 0.0
        checkpoint()

        def _step_ok(run: AnalysisRun, configured: bool) -> bool:
            return configured and run.status == "ok"

        if not (
            _step_ok(detection_run, self.detector is not None)
            or _step_ok(ocr_run, self.ocr is not None)
            or _step_ok(embedding_run, self.embedder is not None)
        ):
            return VisionResult("unavailable", None, tuple(issues), quality_issues, timings)

        evidence = FrameEvidence(
            frame_id=frame_id,
            session_id=session_id,
            captured_at=captured_at,
            quality_score=quality.score if quality is not None else None,
            ocr_lines=ocr_lines,
            detections=detections,
            storage_ref=None,
            clip_embedding=clip_embedding,
            clip_embedding_id=str(frame_id) if clip_embedding is not None else None,
            provenance=EvidenceProvenance(
                pipeline_version=PIPELINE_VERSION,
                processed_width=decoded.width,
                processed_height=decoded.height,
                detection=detection_run,
                ocr=ocr_run,
                embedding=embedding_run,
                quality_issues=list(quality_issues),
                sharpness=getattr(quality, "sharpness", None),
                enhancement=enhancement,
                decoder=getattr(self.decoder, "version", None) or getattr(self.decoder, "name", None),
            ),
        )
        status: PipelineStatus = "complete" if not issues else "partial"
        return VisionResult(
            status,
            evidence,
            tuple(issues),
            quality_issues,
            timings,
            preview_rgb=(decoded.rgb, decoded.width, decoded.height),
        )

    # ----- steps ------------------------------------------------------------

    def _enhance(self, decoded, quality_issues: tuple[str, ...], timings: dict[str, float]):
        """(image for detection/OCR, provenance label). Only flagged frames are changed."""
        if self.enhancer is None:
            return decoded, None
        started = time.perf_counter()
        try:
            # CPU-heavy on large frames: respect the process-wide inference gate.
            with heavy_inference("enhance"):
                image, label = self.enhancer.apply(decoded, quality_issues)
        except Exception:  # noqa: BLE001 - enhancement is best-effort; analyse the original
            return decoded, None
        timings["enhance"] = _ms(started)
        if (image.width, image.height) != (decoded.width, decoded.height):
            return decoded, None
        return image, label

    def run_alert_inference(self, fn: Callable[[], Any]) -> Any:
        """Use the shared bounded executor/gate for ephemeral door crops."""
        return self._invoke(fn, stage="door_crop", timeout_seconds=2.0)

    def _invoke(
        self,
        fn: Callable[..., Any],
        *args: Any,
        stage: str = "vision",
        timeout_seconds: float | None = None,
        wait_for_slot: bool = False,
    ) -> Any:
        timeout = self.step_timeout_seconds if timeout_seconds is None else timeout_seconds
        deadline = time.monotonic() + timeout if timeout is not None else None
        # A timed-out worker waiting for the gate must never start stale work.
        def gated(*call_args: Any) -> Any:
            remaining = (0.0 if stage == "door_crop" else
                         None if deadline is None else max(0.0, deadline - time.monotonic()))
            try:
                with heavy_inference(stage, timeout_seconds=remaining):
                    if deadline is not None and time.monotonic() >= deadline:
                        raise StepTimeout()
                    return fn(*call_args)
            except InferenceBusy as exc:
                raise StepTimeout() from exc

        if self.executor is None or timeout is None:
            return gated(*args)
        if wait_for_slot:
            return self.executor.run(gated, *args, timeout=timeout, wait_for_slot=True)
        return self.executor.run(gated, *args, timeout=timeout)

    def _ocr_timeout(self) -> float | None:
        """Reserve the longer timeout for exactly one OCR call per runtime."""
        with self._ocr_first_call_lock:
            if not self._ocr_first_call_pending:
                return self.step_timeout_seconds
            self._ocr_first_call_pending = False
        if self.ocr_first_call_timeout_seconds is None:
            return self.step_timeout_seconds
        if self.step_timeout_seconds is None:
            return self.ocr_first_call_timeout_seconds
        return max(self.step_timeout_seconds, self.ocr_first_call_timeout_seconds)

    def _detect(self, decoded, issues: list[str], *, live: bool = False) -> tuple[list[ObjectDetection], AnalysisRun]:
        if self.detector is None:
            issues.append("detector_not_configured")
            return [], AnalysisRun(provider="none", status="unavailable")
        run = dict(
            provider=self.detector.name,
            model_version=self.detector.model_version,
            min_confidence=self.detection_config.min_confidence,
        )
        started = time.perf_counter()
        try:
            def detect(image):
                # The same ONNX session is shared by live and retained frames.
                # Never run two detector calls concurrently.
                with self._detector_lock:
                    return self.detector.detect(image)
            if live and self.live_detection_executor is not None:
                # CPU ONNX only (selected by the factory). Its small, bounded
                # lane does not queue behind Paddle/CLIP's heavy-model gate.
                raw = self.live_detection_executor.run(detect, decoded, timeout=2.0)
            else:
                raw = self._invoke(detect, decoded, stage="detection")
            result = normalize_detections(
                raw,
                allowed_labels=self.detector.labels,
                width=decoded.width,
                height=decoded.height,
                config=self.detection_config,
            )
        except StepTimeout:
            issues.append("detector_timeout")
            logger.warning("vision: detector timed out (result discarded)")
            return [], AnalysisRun(status="failed", issue="timeout", latency_ms=_ms(started), **run)
        except ProviderUnavailable:
            issues.append("detector_unavailable")
            return [], AnalysisRun(status="unavailable", latency_ms=_ms(started), **run)
        except InvalidProviderOutput:
            issues.append("detector_invalid_output")
            logger.warning("vision: detector returned invalid output (discarded)")
            return [], AnalysisRun(status="failed", issue="invalid_output", latency_ms=_ms(started), **run)
        except Exception as exc:  # noqa: BLE001 - provider failures are isolated
            issues.append("detector_failed")
            logger.error("vision: detector failed: %s", type(exc).__name__)
            return [], AnalysisRun(status="failed", issue="error", latency_ms=_ms(started), **run)
        return result, AnalysisRun(status="ok", latency_ms=_ms(started), **run)

    def _read(self, decoded, issues: list[str], *, frame_budget: bool = False,
              explicit_timeout: float | None = None) -> tuple[list[OcrLine], AnalysisRun]:
        if self.ocr is None:
            issues.append("ocr_not_configured")
            return [], AnalysisRun(provider="none", status="unavailable")
        run = dict(
            provider=self.ocr.name,
            model_version=self.ocr.model_version,
            min_confidence=self.ocr_config.min_confidence,
        )
        missing = self.ocr_config.languages - self.ocr.languages
        if missing:
            issues.append("ocr_language_unsupported")
            return [], AnalysisRun(status="unavailable", issue="language_unsupported", **run)
        started = time.perf_counter()
        try:
            if explicit_timeout is not None:
                timeout = explicit_timeout
            else:
                timeout = (self.ocr_frame_timeout_seconds if frame_budget
                           and self.ocr_frame_timeout_seconds is not None else self._ocr_timeout())
            def read(image, languages):
                bounded = getattr(self.ocr, "read_with_timeout", None)
                if not callable(bounded):
                    return self.ocr.read(image, languages)
                if explicit_timeout is not None:
                    # Read text: wait for a busy OCR worker instead of failing at once.
                    return bounded(image, languages, timeout=timeout, wait_pending=True)
                return bounded(image, languages, timeout=timeout)
            raw = self._invoke(
                read,
                decoded,
                self.ocr_config.languages,
                stage="ocr",
                timeout_seconds=timeout,
                wait_for_slot=explicit_timeout is not None,
            )
            result = normalize_ocr(
                raw, width=decoded.width, height=decoded.height, config=self.ocr_config
            )
        except StepTimeout:
            issues.append("ocr_timeout")
            logger.warning("vision: OCR timed out (result discarded)")
            return [], AnalysisRun(status="failed", issue="timeout", latency_ms=_ms(started), **run)
        except ProviderUnavailable:
            issues.append("ocr_unavailable")
            return [], AnalysisRun(status="unavailable", latency_ms=_ms(started), **run)
        except (InvalidProviderOutput, UnsupportedOcrLanguage):
            issues.append("ocr_invalid_output")
            logger.warning("vision: OCR returned invalid output (discarded)")
            return [], AnalysisRun(status="failed", issue="invalid_output", latency_ms=_ms(started), **run)
        except Exception as exc:  # noqa: BLE001
            issues.append("ocr_failed")
            logger.error("vision: OCR failed: %s", type(exc).__name__)
            return [], AnalysisRun(status="failed", issue="error", latency_ms=_ms(started), **run)
        return result, AnalysisRun(status="ok", latency_ms=_ms(started), **run)

    def read_text(self, image: DecodedImage, *, timeout_seconds: float | None = None) -> tuple[list[OcrLine], AnalysisRun]:
        """Run only OCR for an already-decoded ephemeral frame.

        With ``timeout_seconds`` (explicit Read text) the whole call, including
        waiting for a busy OCR worker, is bounded by that budget.
        """
        return self._read(image, [], explicit_timeout=timeout_seconds)

    def _embed(self, decoded, issues: list[str]) -> tuple[list[float] | None, AnalysisRun]:
        if self.embedder is None:
            return None, AnalysisRun(provider="none", status="unavailable")
        run = dict(
            provider=self.embedder.name,
            model_version=self.embedder.model_version,
        )
        started = time.perf_counter()
        try:
            vector = self._invoke(
                self.embedder.embed_rgb, decoded.rgb, decoded.width, decoded.height, stage="embedding"
            )
            from app.services.vision.embeddings.validation import validate_embedding_vector

            validated = validate_embedding_vector(vector, dimensions=self.embedding_dimensions)
        except StepTimeout:
            issues.append("embedding_timeout")
            logger.warning("vision: embedding timed out (result discarded)")
            return None, AnalysisRun(status="failed", issue="timeout", latency_ms=_ms(started), **run)
        except (EmbeddingUnavailable, InvalidEmbeddingVector):
            issues.append("embedding_unavailable")
            return None, AnalysisRun(status="unavailable", latency_ms=_ms(started), **run)
        except Exception as exc:  # noqa: BLE001
            issues.append("embedding_failed")
            logger.error("vision: embedding failed: %s", type(exc).__name__)
            return None, AnalysisRun(status="failed", issue="error", latency_ms=_ms(started), **run)
        return validated, AnalysisRun(status="ok", latency_ms=_ms(started), **run)


__all__ = [
    "ConsentRequired",
    "ImageValidationError",
    "InferenceExecutor",
    "PIPELINE_VERSION",
    "ProcessingCancelled",
    "StepTimeout",
    "VisionPipeline",
    "VisionResult",
]
