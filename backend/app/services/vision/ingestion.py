"""Controlled frame ingestion: owner frame -> vision pipeline -> evidence stores.

Order of checks (cheapest and most privacy-relevant first; nothing touches the
image bytes until all of them pass):
  1. session active and camera consent granted (403 / 409);
  2. per-session rate limit and minimum sampling interval (429 + Retry-After);
  3. one frame in flight per session (429) and a global concurrency bound
     (503 + Retry-After): backpressure instead of an unbounded queue;
  4. duplicate suppression: an identical frame (SHA-256 of the bytes) recently
     seen in this session is answered from the earlier result, not re-run;
  5. the pipeline validates format/size/dimensions/timestamp, decodes, runs the
     configured providers with timeouts, and is CANCELLED between stages if
     consent is withdrawn or the session ends meanwhile;
  6. consent is re-checked AFTER processing; evidence is only stored if it is
     still granted (a withdrawal during inference discards the result).

Never persist raw images. Optional downstream storage accepts only anonymized
selected stills with explicit image consent. Never log pixels, hashes, OCR or tokens.
Logged: reason codes, counts, latencies.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import OrderedDict, deque
from statistics import median
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.core.datetime_utils import utc_now
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    ServiceUnavailableError,
    TooManyRequestsError,
)
from app.schemas.evidence import FrameEvidence, OcrLine
from app.services.memory.visual_memory import VisualMemory, VisualMemoryRefused
from app.services.memory.semantic_search import SemanticFrameHit, search as semantic_search
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import SessionRegistry
from app.services.storage.memory_store import SessionStore
from app.services.vision.embeddings.similarity import cosine_distance
from app.services.vision.color_brightness import SceneAppearance, analyze_central_region
from app.services.vision.image_validation import ImageValidationError
from app.services.vision.pipeline import ConsentRequired, ProcessingCancelled, VisionResult
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import reading_order
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vision.factory import VisionRuntime
from app.services.vision.frame_persistence import persist_frame_metadata
from app.services.vision.session_frame import process_session_frame
from app.services.grounding.evidence import SelectionPolicy
from app.services.inference_gate import GATE

# Explicit Read text: one bounded answer, never a "still busy" loop. One OCR
# run on a sign takes ~5-8 s on the demo laptop (CPU, EN+AR), so the budget
# must exceed that. The phone waits a little longer for the HTTP reply.
READ_TEXT_BUDGET_SECONDS = 14.0
# How long Read text reuses background OCR already running on a current frame
# (cheaper than starting a second OCR run behind it).
READ_TEXT_REUSE_WAIT_SECONDS = 6.0
# A finished OCR result is reused only from a frame this recent; otherwise the
# newest frame is read (~1.5-2 s with the capped detector).
READ_TEXT_REUSE_MAX_AGE_SECONDS = 4.0

logger = logging.getLogger(__name__)

_DEDUP_WINDOW = 8


@dataclass(frozen=True)
class IngestOutcome:
    status: str  # complete | partial | unavailable | duplicate
    frame_id: UUID | None
    evidence: FrameEvidence | None
    issues: tuple[str, ...]
    quality_issues: tuple[str, ...]
    timings_ms: dict[str, float]
    stored: bool


@dataclass(frozen=True)
class ReadTextOutcome:
    frame_id: UUID | None
    captured_at: datetime | None
    lines: tuple[OcrLine, ...]
    refreshed: bool = False
    processed_at: datetime | None = None
    reason_code: str | None = None


@dataclass
class _SessionState:
    last_accepted: float | None = None
    in_flight: bool = False
    in_flight_captured_at: datetime | None = None
    processing_started_at: datetime | None = None
    in_flight_done: threading.Event = field(default_factory=threading.Event)
    in_flight_ocr: bool = False
    ocr_done: threading.Event = field(default_factory=threading.Event)
    recent: OrderedDict[str, IngestOutcome] = field(default_factory=OrderedDict)
    sharpness_history: deque = field(default_factory=lambda: deque(maxlen=120))
    last_quality_capture: datetime | None = None


class FrameIngestionService:
    def __init__(
        self,
        *,
        registry: SessionRegistry,
        store: SessionStore,
        visual_memory: VisualMemory,
        runtime: VisionRuntime,
        min_interval_ms: int,
        rate_limit_per_minute: int,
        max_concurrent: int,
        retention: timedelta,
        clock: Callable[[], datetime] = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
        max_tracked_sessions: int = 10_000,
        embedding_duplicate_max_distance: float = 0.06,
        embedding_dedup_lookback: int = 8,
        vlm_frame_cache: EphemeralVlmFrameCache | None = None,
        alerts: object | None = None,
        image_storage=None,
    ) -> None:
        self._registry = registry
        self._store = store
        self._memory = visual_memory
        self._runtime = runtime
        self._vlm_frame_cache = vlm_frame_cache
        # Bonus B-01 (PROPOSED): ProactiveAlertService, only when PROACTIVE_ALERTS_ENABLED=true.
        self._alerts = alerts
        self._image_storage = image_storage
        self._min_interval = min_interval_ms / 1000.0
        self._limiter = SlidingWindowRateLimiter(
            max_requests=rate_limit_per_minute, window_seconds=60, clock=clock, max_tracked_keys=max_tracked_sessions
        )
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self._ocr_slot = threading.BoundedSemaphore(1)
        self._preview_slot = threading.BoundedSemaphore(1)
        self._retention = retention
        self._clock = clock
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._sessions: OrderedDict[UUID, _SessionState] = OrderedDict()
        self._max_sessions = max_tracked_sessions
        self._embedding_dup_max_distance = embedding_duplicate_max_distance
        self._embedding_dedup_lookback = max(1, min(embedding_dedup_lookback, 100))
        self.counters: dict[str, int] = {}
        self._last_processing: dict[str, float] = {}
        self._last_preview_capture_at: datetime | None = None
        self._started_monotonic = monotonic()
        self._queue_waits: OrderedDict[UUID, float] = OrderedDict()
        self._last_completed_analysis_at: datetime | None = None

    # ----- public ---------------------------------------------------------------------

    def wants_ocr(self, session_id: UUID) -> bool:
        """Alert hint: a sign is likely in view, so read text on every sampled frame."""
        wants = getattr(self._alerts, "wants_ocr", None)
        try:
            return bool(callable(wants) and wants(session_id))
        except Exception:  # noqa: BLE001 - a hint must never break sampling
            return False

    def door_assessment(self, session_id, captured_at, bbox):
        from app.services.alerts.door import DoorAssessment
        if self._alerts is None:
            return DoorAssessment("unsure")
        return self._alerts.door_assessment(session_id, captured_at, bbox)

    def preview_ingest(self, *, session_id, image_bytes, content_type, captured_at) -> None:
        """Bounded live lane: fresh CPU ONNX boxes, independently of OCR/CLIP."""
        if self._vlm_frame_cache is None or not self._preview_slot.acquire(blocking=False):
            return
        try:
            snap = self._registry.media_snapshot(session_id)
            if not snap.consent.camera or not snap.consent.live_stream:
                return
            result = self._runtime.pipeline().process_frame(
                session_id=session_id, consent=snap.consent, session_active=True,
                captured_at=captured_at, image_bytes=image_bytes, declared_mime=content_type,
                preview_only=True, should_continue=lambda: self._still_consented(session_id),
            )
            if "detection" in result.timings_ms:
                latency = getattr(self._runtime, "latency", None)
                if latency is not None:
                    latency.add({"live_detection": result.timings_ms["detection"]})
            # Live consent can change while decoding, independently of camera consent.
            if self._registry.media_snapshot(session_id).consent.live_stream:
                self._publish_current(session_id, result)
        finally:
            self._preview_slot.release()

    def _publish_current(self, session_id: UUID, result: VisionResult) -> None:
        evidence = result.evidence
        if self._vlm_frame_cache is None or evidence is None or result.preview_rgb is None:
            return
        if evidence.session_id != session_id:
            return
        early = False
        with self._lock:
            if not self._still_consented(session_id):
                return
            rgb, width, height = result.preview_rgb
            previous = self._vlm_frame_cache.get(session_id, evidence.frame_id)
            evidence = self._retain_same_capture_ocr(evidence, previous.evidence if previous else None)
            self._vlm_frame_cache.put(session_id, evidence.frame_id, rgb, width, height, evidence=evidence)
            for stage in ("detection", "ocr", "embedding"):
                run = getattr(evidence.provenance, stage, None)
                prior = getattr(previous.evidence.provenance, stage, None) if previous and previous.evidence else None
                if run is not None and run.status == "ok" and (prior is None or prior.status != "ok"):
                    self._count(f"completed_{stage}")
                    self._last_completed_analysis_at = self._clock()
            if previous is None and result.quality_issues:
                self._count("quality_flagged")
            state = self._sessions.get(session_id)
            if (state is not None and state.in_flight_captured_at == evidence.captured_at
                    and evidence.provenance is not None
                    and evidence.provenance.ocr.status in ("ok", "failed", "unavailable")):
                state.in_flight_ocr = False
                state.ocr_done.set()
            sharpness = evidence.provenance.sharpness if evidence.provenance else None
            if state is not None and sharpness is not None and state.last_quality_capture != evidence.captured_at:
                state.last_quality_capture = evidence.captured_at
                state.sharpness_history.append(sharpness)
                values = state.sharpness_history
                logger.debug("vision_sharpness session_id=%s min=%.4f median=%.4f max=%.4f samples=%d",
                    str(session_id), min(values), median(values), max(values), len(values))
            if (state is not None and state.in_flight_captured_at == evidence.captured_at
                    and evidence.provenance is not None and evidence.provenance.detection.status != "skipped"):
                state.in_flight_done.set()  # detection answers need not wait for OCR/CLIP
            if (self._alerts is not None
                    and callable(getattr(self._alerts, "observe_proximity", None))
                    and evidence.provenance.detection.status != "skipped"
                    and (previous is None or previous.evidence is None
                         or previous.evidence.provenance.detection.status != "ok")):
                early = True
            self._count("current_frame_published")
            if self._last_preview_capture_at is None or evidence.captured_at > self._last_preview_capture_at:
                self._last_preview_capture_at = evidence.captured_at
        # Crop inference must not hold the cache/session mutex.
        if early and self._still_consented(session_id):
            try:
                if callable(getattr(self._alerts, "observe_detection", None)):
                    self._alerts.observe_detection(evidence, preview_rgb=result.preview_rgb,
                        should_continue=lambda: self._still_consented(session_id))
                else:
                    self._alerts.observe_proximity(evidence)
            except Exception as exc:  # noqa: BLE001 - alert failures cannot break publication
                logger.warning("frame ingest: early detection alert evaluation failed (%s)", type(exc).__name__)

    def current_frames(self, session_id: UUID) -> list[FrameEvidence]:
        if self._vlm_frame_cache is None or not self._still_consented(session_id):
            return []
        now = self._clock()
        return sorted(
            (f for f in self._vlm_frame_cache.current_evidence(session_id)
             if -5 <= (now - f.captured_at).total_seconds() <= SelectionPolicy().current_window.total_seconds()),
            key=lambda f: (f.captured_at, str(f.frame_id)), reverse=True,
        )

    def recent_door_frames(self, session_id: UUID) -> list[FrameEvidence]:
        """All recent detector results, including early and near-duplicate captures."""
        if self._vlm_frame_cache is None or not self._still_consented(session_id):
            return []
        now = self._clock()
        return self.filter_current_scene(session_id, [
            f for f in self._vlm_frame_cache.recent_analysed(session_id)
            if 0 <= (now - f.captured_at).total_seconds() <= 5
        ])

    def filter_current_scene(self, session_id: UUID, frames: list[FrameEvidence]) -> list[FrameEvidence]:
        floor = self._vlm_frame_cache.scene_floor(session_id) if self._vlm_frame_cache is not None else None
        return [f for f in frames if f.session_id == session_id and (floor is None or f.captured_at >= floor)]

    def current_observations(self, session_id: UUID) -> list[FrameEvidence]:
        """One current-evidence source for overlays and questions; no history promotion."""
        if not self._still_consented(session_id):
            return []
        versions = {(f.frame_id, f.captured_at): f for f in
                    self._store.list_recent_frame_evidence(session_id, limit=20)}
        for frame in self.current_frames(session_id):
            versions[(frame.frame_id, frame.captured_at)] = frame
        now = self._clock()
        current = [f for f in self.filter_current_scene(session_id, list(versions.values()))
                   if -5 <= (now-f.captured_at).total_seconds() <= SelectionPolicy().current_window.total_seconds()]
        current.sort(key=lambda f: (f.captured_at, str(f.frame_id)), reverse=True)
        detected = [f for f in current if f.provenance is None or f.provenance.detection.status == "ok"]
        return detected or [f for f in current if f.provenance is not None and f.provenance.ocr.status == "ok"]

    def note_queue_wait(self, session_id: UUID, milliseconds: float) -> None:
        with self._lock:
            self._queue_waits[session_id] = milliseconds
            self._queue_waits.move_to_end(session_id)
            while len(self._queue_waits) > self._max_sessions:
                self._queue_waits.popitem(last=False)

    def question_diagnostics(self, session_id: UUID) -> dict:
        frames = self._store.list_recent_frame_evidence(session_id, limit=20)
        if self._vlm_frame_cache is not None:
            frames += self._vlm_frame_cache.current_evidence(session_id)
        now = self._clock()
        overlay = self.current_observations(session_id)
        def age(stage=None):
            times = [f.captured_at for f in frames if stage is None or
                     (f.provenance is not None and getattr(f.provenance, stage).status == "ok")]
            return max(0.0, (now - max(times)).total_seconds()) if times else None
        return {"latest_preview_age_seconds": age(), "latest_detection_age_seconds": age("detection"),
                "latest_ocr_age_seconds": age("ocr"), "queue_wait_ms": self._queue_waits.get(session_id),
                "overlay_frame_id": str(overlay[0].frame_id) if overlay else None}

    def ingest(
        self,
        *,
        session_id: UUID,
        image_bytes: bytes,
        content_type: str | None,
        captured_at: datetime,
        run_ocr: bool = True,
    ) -> IngestOutcome:
        self._require_camera_consent(session_id)

        decision = self._limiter.check(str(session_id))
        if not decision.allowed:
            self._count("rejected_rate_limit")
            raise TooManyRequestsError(
                "Frame rate limit exceeded for this session.",
                retry_after_seconds=decision.retry_after_seconds,
                error="frame_rate_limited",
            )

        digest = hashlib.sha256(image_bytes).hexdigest()
        with self._lock:
            state = self._state(session_id)
            if digest in state.recent:
                previous = state.recent[digest]
                # An identical new capture still needs periodic real analysis.
                # Never re-date cached detections/OCR to keep a stationary view alive.
                if previous.evidence is not None and captured_at <= previous.evidence.captured_at:
                    self._count("duplicate")
                    return IngestOutcome("duplicate", previous.frame_id, None, previous.issues,
                                         previous.quality_issues, {}, False)
            now = self._monotonic()
            if state.last_accepted is not None and now - state.last_accepted < self._min_interval:
                wait = self._min_interval - (now - state.last_accepted)
                self._count("rejected_sampling_interval")
                raise TooManyRequestsError(
                    "Frames are being sent faster than the sampling interval.",
                    retry_after_seconds=max(1, round(wait + 0.499)),
                    error="frame_sampling_interval",
                )
            if state.in_flight:
                self._count("rejected_in_flight")
                raise TooManyRequestsError(
                    "A frame for this session is still being processed.",
                    retry_after_seconds=1,
                    error="frame_in_flight",
                )
            if not self._slots.acquire(blocking=False):
                self._count("rejected_backpressure")
                raise ServiceUnavailableError(
                    "Frame processing is at capacity. Retry shortly.",
                    error="frame_backpressure",
                    retry_after_seconds=1,
                )
            state.in_flight = True
            state.in_flight_captured_at = captured_at
            state.processing_started_at = self._clock()
            self._count("processing_started")
            self._count("accepted")
            state.in_flight_done = threading.Event()
            state.in_flight_ocr = run_ocr
            state.ocr_done = threading.Event()
            previous_accepted, state.last_accepted = state.last_accepted, now

        stage = "processing"
        try:
            result = self._process(session_id, image_bytes, content_type, captured_at, run_ocr)
            self._publish_current(session_id, result)
            stage = "duplicate_refresh"
            near = self._near_duplicate_match(session_id, result)
            if near is not None:
                self._refresh_near_duplicate(session_id, near, result)
                if result.evidence is not None and self._alerts is not None:
                    try:
                        # Use fresh detection geometry, but cite the retained
                        # observation rather than an unstored duplicate's id.
                        self._alerts.observe_door(result.evidence.model_copy(update={"frame_id": near.frame_id}),
                                                  preview_rgb=result.preview_rgb)
                    except Exception as exc:  # noqa: BLE001 - alerts are best-effort
                        logger.warning("frame ingest: near-duplicate door evaluation failed (%s)", type(exc).__name__)
                self._count("near_duplicate")
                with self._lock:
                    self._state(session_id).last_accepted = previous_accepted
                return IngestOutcome(
                    "duplicate",
                    near.frame_id,
                    None,
                    (*result.issues, "near_duplicate"),
                    result.quality_issues,
                    result.timings_ms,
                    False,
                )
            stage = "storage"
            stored = self._store_if_still_consented(session_id, result)
            if (
                stored
                and result.evidence is not None
                and result.preview_rgb is not None
                and self._vlm_frame_cache is not None
            ):
                rgb, width, height = result.preview_rgb
                stage = "preview_cache"
                # Keep the completed evidence visible across the store/cache
                # handoff: a question may already hold an older store snapshot.
                cached = self._vlm_frame_cache.get(session_id, result.evidence.frame_id)
                self._vlm_frame_cache.put(session_id, result.evidence.frame_id, rgb, width, height,
                    evidence=self._retain_same_capture_ocr(result.evidence,
                        cached.evidence if cached else None))
            if stored and result.evidence is not None and self._alerts is not None:
                try:
                    self._alerts.observe(result.evidence, preview_rgb=result.preview_rgb)
                except Exception as exc:  # noqa: BLE001 - alerts are best-effort, never block ingest
                    logger.warning("frame ingest: alert evaluation failed (%s)", type(exc).__name__)
            if stored and result.evidence is not None and self._image_storage is not None:
                # Independent bounded work, after live publication and warnings.
                # Near/byte duplicates never enter this optional persistence lane.
                self._image_storage.submit(result.evidence, result.preview_rgb)
        except ImageValidationError:
            # A rejected (invalid/stale) frame does not use up the sampling slot,
            # so the client's next valid frame is not delayed. It still counted
            # against the per-minute rate limit above.
            self._count("rejected_validation")
            with self._lock:
                self._state(session_id).last_accepted = previous_accepted
            raise
        except Exception as exc:
            # Preserve the original exception/API semantics, with only a fixed,
            # content-free phase label for the background worker diagnostics.
            try:
                exc._frame_ingest_stage = stage
            except (AttributeError, TypeError):
                pass
            raise
        finally:
            self._slots.release()
            with self._lock:
                completed_at = self._clock()
                self._last_processing = {
                    "capture_age_at_start_seconds": (state.processing_started_at - captured_at).total_seconds(),
                    "capture_age_at_completion_seconds": (completed_at - captured_at).total_seconds(),
                    "processing_seconds": (completed_at - state.processing_started_at).total_seconds(),
                }
                self._count("processing_completed")
                state.in_flight = False
                state.in_flight_ocr = False
                state.ocr_done.set()
                state.in_flight_captured_at = None
                state.in_flight_done.set()

        outcome = IngestOutcome(
            status=result.status,
            frame_id=result.evidence.frame_id if result.evidence else None,
            evidence=result.evidence if stored else None,
            issues=result.issues,
            quality_issues=result.quality_issues,
            timings_ms=result.timings_ms,
            stored=stored,
        )
        with self._lock:
            recent = self._state(session_id).recent
            recent[digest] = outcome
            while len(recent) > _DEDUP_WINDOW:
                recent.popitem(last=False)
        self._count(f"processed_{result.status}")
        stats = getattr(self._runtime, "latency", None)
        if stats is not None:
            stats.add(result.timings_ms)
        logger.info(
            "frame ingest: status=%s issues=%s stored=%s decode_ms=%s detection_ms=%s ocr_ms=%s",
            result.status, ",".join(result.issues) or "-", stored,
            result.timings_ms.get("decode"), result.timings_ms.get("detection"), result.timings_ms.get("ocr"),
        )
        return outcome

    def forget_session(self, session_id: UUID) -> int:
        """Delete derived evidence and ingestion state of an ended/expired session."""
        with self._lock:
            state = self._sessions.pop(session_id, None)
            if state is not None:
                state.in_flight_done.set()
                state.ocr_done.set()
        if self._vlm_frame_cache is not None:
            self._vlm_frame_cache.forget_session(session_id)
        self._queue_waits.pop(session_id, None)
        if self._alerts is not None:
            self._alerts.forget_session(session_id)
        removed = self._store.delete_frames(session_id)
        removed_memory = self._memory.delete_session(session_id)
        return removed + removed_memory

    def wait_for_current_frame(self, session_id: UUID, *, timeout_seconds: float = 1.0) -> None:
        """Wait only for a recent frame already in flight, never for future captures.

        The caller must reload evidence and apply its usual freshness/quality
        checks. Completion is not evidence of freshness or successful inference.
        No ingestion/model lock is held while waiting; concurrent questions share
        the same completion event and cannot trigger duplicate processing.
        """
        if timeout_seconds <= 0 or not self._still_consented(session_id):
            return
        window = SelectionPolicy().current_window.total_seconds()
        now = self._clock()
        recent = self._store.list_recent_frame_evidence(session_id, limit=20)
        recent += self.current_frames(session_id)
        recent = self.filter_current_scene(session_id, recent)
        if any(-5 <= (now - f.captured_at).total_seconds() <= window
               and (f.provenance is None or f.provenance.detection.status != "skipped") for f in recent):
            return
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None or not state.in_flight or state.in_flight_captured_at is None:
                return
            age = (self._clock() - state.in_flight_captured_at).total_seconds()
            if not -5 <= age < window:
                return
            done = state.in_flight_done
            timeout = min(timeout_seconds, 1.0, window - age)
        self._count("current_frame_waits")
        completed = done.wait(timeout=timeout)
        self._count("current_frame_wait_completed" if completed else "current_frame_wait_timeout")

    def read_latest_text(self, session_id: UUID, *, max_age_seconds: float = 3.0,
                         budget_seconds: float = READ_TEXT_BUDGET_SECONDS) -> ReadTextOutcome:
        # Reuse an OCR stage already processing this session (its result is for
        # a current frame), then read directly. Never answer "busy" just because
        # background OCR was running: the whole call is bounded by one budget.
        deadline = time.monotonic() + budget_seconds
        # Reuse only OCR of frames captured shortly before the user tapped, even
        # if that OCR finishes several seconds later.
        not_before = self._clock() - timedelta(seconds=READ_TEXT_REUSE_MAX_AGE_SECONDS)
        outcome = self._read_latest_text_once(session_id, max_age_seconds=max_age_seconds,
                                              deadline=deadline, not_before=not_before)
        if outcome.reason_code == "ocr_busy":
            pending = self._pending_ocr(session_id)
            if pending is not None:
                pending.wait(timeout=max(0.0, min(READ_TEXT_REUSE_WAIT_SECONDS, deadline - time.monotonic())))
            outcome = self._read_latest_text_once(session_id, max_age_seconds=max_age_seconds,
                                                  deadline=deadline, force=True, not_before=not_before)
        return outcome

    def _pending_ocr(self, session_id: UUID) -> threading.Event | None:
        with self._lock:
            state = self._sessions.get(session_id)
            return state.ocr_done if state is not None and state.in_flight and state.in_flight_ocr else None

    def _read_latest_text_once(self, session_id: UUID, *, max_age_seconds: float,
                               deadline: float | None = None, force: bool = False,
                               not_before: datetime | None = None) -> ReadTextOutcome:
        """Reuse current OCR, or read a fresh cached frame once. Never re-date it.

        max_age_seconds bounds the input age for a NEW OCR call. Completed OCR
        keeps its capture timestamp and the existing answer freshness window.
        """
        self._require_camera_consent(session_id)
        recent = self._store.list_recent_frame_evidence(session_id, limit=1)
        current = self.current_frames(session_id)
        versions = {(f.frame_id, f.captured_at): f for f in current}
        for frame in recent:
            cached = versions.get((frame.frame_id, frame.captured_at))
            if cached is None or frame.captured_at >= cached.captured_at:
                versions[(frame.frame_id, frame.captured_at)] = self._retain_same_capture_ocr(frame, cached)
        candidates = sorted(versions.values(), key=lambda f: f.captured_at, reverse=True)
        candidates = self.filter_current_scene(session_id, candidates)
        # Match question-time OCR selection: completed empty/failed results
        # supersede older text; raw previews cannot shadow observed current OCR.
        # Read text answers for what the camera sees NOW: a finished OCR result is
        # reused only from a frame a few seconds old (a 9 s old empty result
        # answered "no text" while the user already pointed at a sign).
        if not_before is None:
            not_before = self._clock() - timedelta(seconds=READ_TEXT_REUSE_MAX_AGE_SECONDS)
        observed = [f for f in candidates
                    if (f.provenance is None or f.provenance.ocr.status == "ok")
                    and -5 <= (self._clock() - f.captured_at).total_seconds()
                    and f.captured_at >= not_before]
        recent = observed or candidates
        if not recent:
            return ReadTextOutcome(None, None, (), reason_code="no_current_frame")
        evidence = recent[0]
        ocr_run = evidence.provenance.ocr if evidence.provenance is not None else None
        age = (self._clock() - evidence.captured_at).total_seconds()
        if age < -5 or age > SelectionPolicy().current_window.total_seconds():
            return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (), reason_code="no_current_frame")
        stale = ocr_run is None or ocr_run.status != "ok"
        refreshed = False
        processed_at = None
        if stale and self._vlm_frame_cache is not None:
            if not force and self._pending_ocr(session_id) is not None:
                return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (), reason_code="ocr_busy")
            if age > max_age_seconds:
                return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (), reason_code="no_recent_ocr_input")
            cached = self._vlm_frame_cache.get(session_id, evidence.frame_id, evidence.captured_at)
            if cached is None and self._vlm_frame_cache.get(session_id, evidence.frame_id) is not None:
                return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (), reason_code="frame_changed")
            if cached is not None:
                if cached.evidence is not None and cached.evidence.captured_at != evidence.captured_at:
                    return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (), reason_code="frame_changed")
                # A second simultaneous Read text is answered "busy" (the phone
                # never sends two); it must not queue a duplicate OCR call.
                if not self._ocr_slot.acquire(blocking=False):
                    return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (), reason_code="ocr_busy")
                try:
                    if deadline is None:
                        lines, run = self._runtime.pipeline().read_text(
                            DecodedImage(cached.width, cached.height, cached.rgb))
                    else:
                        lines, run = self._runtime.pipeline().read_text(
                            DecodedImage(cached.width, cached.height, cached.rgb),
                            timeout_seconds=max(0.5, deadline - time.monotonic()))
                    processed_at = self._clock()
                    self._require_camera_consent(session_id)
                    if run.status != "ok":
                        return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (),
                                               processed_at=processed_at,
                                               reason_code="ocr_busy" if run.issue == "timeout" else "ocr_not_available")
                    if (processed_at - evidence.captured_at) > SelectionPolicy().current_window:
                        return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (),
                                               processed_at=processed_at, reason_code="ocr_expired")
                    current = self._vlm_frame_cache.get(session_id, evidence.frame_id, evidence.captured_at)
                    stored_current = self._resolve_stored_frame(session_id, evidence.frame_id)
                    if not self.filter_current_scene(session_id, [evidence]):
                        return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (),
                                               processed_at=processed_at, reason_code="frame_changed")
                    if (current is None
                            or (stored_current is not None and stored_current.captured_at > evidence.captured_at)):
                        # Same scene, but a near-identical newer capture replaced
                        # this one during the read (every ~1 s on a steady view).
                        # The text is what the camera saw at the tap: answer with
                        # it, but never store it over the newer capture.
                        read = tuple(reading_order([line for line in lines
                                                    if len(line.text.strip()) >= 2 and line.confidence >= 0.6]))
                        return ReadTextOutcome(evidence.frame_id, evidence.captured_at, read, False,
                                               processed_at, None if read else "no_readable_text")
                    if evidence.provenance is not None:
                        evidence = current.evidence or evidence
                        provenance = evidence.provenance.model_copy(update={"ocr": run})
                        evidence = evidence.model_copy(update={"ocr_lines": lines, "provenance": provenance})
                        self._vlm_frame_cache.put(session_id, evidence.frame_id, cached.rgb,
                                                  cached.width, cached.height, evidence=evidence)
                        refreshed = True
                finally:
                    self._ocr_slot.release()
        if stale and not refreshed:
            return ReadTextOutcome(evidence.frame_id, evidence.captured_at, (), reason_code="ocr_not_available")
        lines = tuple(
            reading_order([line for line in evidence.ocr_lines if len(line.text.strip()) >= 2 and line.confidence >= 0.6])
        )
        if (lines or refreshed) and evidence.provenance is not None:
            # Progressive previews may not have a database row yet. Persist
            # derived OCR metadata, never pixels, with the original capture time.
            self._store_if_still_consented(session_id, VisionResult("complete", evidence))
            if self._alerts is not None:
                try:
                    self._alerts.observe(evidence)
                except Exception as exc:  # noqa: BLE001 - warning delivery cannot break Read text
                    logger.warning("frame ingest: explicit OCR alert evaluation failed (%s)", type(exc).__name__)
        return ReadTextOutcome(evidence.frame_id, evidence.captured_at, lines, refreshed,
                               processed_at, None if lines else "no_readable_text")

    def analyze_latest_appearance(self, session_id: UUID) -> tuple[UUID, datetime, SceneAppearance] | None:
        """Analyze colour and luminance from the newest ephemeral frame preview."""
        self._require_camera_consent(session_id)
        recent = self._store.list_recent_frame_evidence(session_id, limit=1)
        recent = sorted([*self.current_frames(session_id), *recent], key=lambda f: f.captured_at, reverse=True)
        if not recent or self._vlm_frame_cache is None:
            return None
        evidence = recent[0]
        if not -5 <= (self._clock() - evidence.captured_at).total_seconds() <= SelectionPolicy().current_window.total_seconds():
            return None
        cached = self._vlm_frame_cache.get(session_id, evidence.frame_id)
        if cached is None:
            return None
        if cached.evidence is not None and cached.evidence.captured_at != evidence.captured_at:
            return None
        return (
            evidence.frame_id,
            evidence.captured_at,
            analyze_central_region(cached.rgb, cached.width, cached.height),
        )

    def search_by_meaning(self, session_id: UUID, text: str, *, limit: int = 12) -> list[SemanticFrameHit]:
        """Encode text with CLIP and search derived frame evidence in one session."""
        query = text.strip()
        if not query or len(query) > 200:
            raise ValueError("search text must contain 1 to 200 characters")
        self._require_camera_consent(session_id)
        embedder = self._runtime.pipeline().embedder
        embed_text = getattr(embedder, "embed_text", None)
        if not callable(embed_text):
            raise RuntimeError("text-to-image search is unavailable")
        results = semantic_search(self._memory, embedder, session_id, query,
                                  now=self._clock(), retention=self._retention, limit=limit)
        self._require_camera_consent(session_id)
        # Re-fetch after inference so expiration/deletion during encoding cannot
        # return stale evidence. Reads remain session scoped in both stores.
        now = self._clock()
        retained = {(f.frame_id, f.captured_at) for f in self._memory.fetch_observations(
            session_id, [h.evidence.frame_id for h in results])
            if now-self._retention < f.captured_at <= now}
        return [h for h in results if (h.evidence.frame_id, h.evidence.captured_at) in retained]

    def sweep(self) -> int:
        """Forget sessions that are no longer active; purge expired visual memory.

        Called after each session-cleanup run, so expiry (which has no request)
        also deletes derived evidence.
        """
        with self._lock:
            tracked = list(self._sessions)
        removed = 0
        for session_id in tracked:
            if not self._is_active(session_id):
                removed += self.forget_session(session_id)
        removed += self._memory.purge_expired(self._clock())
        return removed

    # ----- internals -------------------------------------------------------------------

    def _count(self, key: str) -> None:
        self.counters[key] = self.counters.get(key, 0) + 1

    def _near_duplicate_match(self, session_id: UUID, result: VisionResult) -> FrameEvidence | None:
        """CLIP near-duplicate within the session (after pipeline, before store).

        Uses ``VisualMemory.search_similar`` for session-scoped historical frames,
        then falls back to the session store recent list. No match without embeddings.
        """
        ev = result.evidence
        if ev is None or ev.clip_embedding is None:
            return None
        query = ev.clip_embedding
        limit = self._embedding_dedup_lookback
        try:
            hits = self._memory.search_similar(session_id, query, limit=limit)
        except Exception:
            hits = []
        for h in hits:
            if h.frame_id == ev.frame_id:
                continue
            if h.distance > self._embedding_dup_max_distance:
                break
            prior = self._resolve_stored_frame(session_id, h.frame_id)
            if prior is not None and self._can_refresh_duplicate(prior, ev):
                return prior
        for previous in self._store.list_recent_frame_evidence(session_id, limit=limit):
            if previous.session_id != session_id or previous.clip_embedding is None:
                continue
            if previous.frame_id == ev.frame_id:
                continue
            try:
                if (cosine_distance(query, previous.clip_embedding) <= self._embedding_dup_max_distance
                        and self._can_refresh_duplicate(previous, ev)):
                    return previous
            except ValueError:
                continue
        return None

    @staticmethod
    def _retain_same_capture_ocr(current: FrameEvidence, previous: FrameEvidence | None) -> FrameEvidence:
        if (previous is not None and previous.frame_id == current.frame_id
                and previous.session_id == current.session_id
                and previous.captured_at == current.captured_at
                and previous.provenance is not None and previous.provenance.ocr.status == "ok"
                and current.provenance is not None and current.provenance.ocr.status == "skipped"):
            return current.model_copy(update={"ocr_lines": previous.ocr_lines,
                "provenance": current.provenance.model_copy(update={"ocr": previous.provenance.ocr})})
        return current

    @staticmethod
    def _can_refresh_duplicate(previous: FrameEvidence, current: FrameEvidence) -> bool:
        """Similarity alone cannot erase a reliable historical object sighting.

        A degraded capture or a lost reliable label gets its own observation.
        Never copy old labels onto the new capture or renew the old capture's TTL.
        """
        prior = previous.provenance
        if prior is not None and prior.ocr.status == "ok" and not prior.quality_issues:
            threshold = SelectionPolicy().min_ocr_confidence
            text = {line.text for line in previous.ocr_lines if line.text.strip() and line.confidence >= threshold}
            fresh = current.provenance
            if text and (fresh is None or fresh.ocr.status != "ok" or fresh.quality_issues
                         or not text <= {line.text for line in current.ocr_lines if line.confidence >= threshold}):
                return False  # Keep the old text on its own genuine capture.
        if prior is None or prior.detection.status != "ok" or prior.quality_issues:
            return True
        labels = {d.label for d in previous.detections if d.confidence >= 0.70}
        if not labels:
            return True
        fresh = current.provenance
        return (fresh is not None and fresh.detection.status == "ok" and not fresh.quality_issues
                and labels <= {d.label for d in current.detections if d.confidence >= 0.70})

    def _resolve_stored_frame(self, session_id: UUID, frame_id: UUID) -> FrameEvidence | None:
        cached = next((f for f in self.current_frames(session_id) if f.frame_id == frame_id), None)
        for frame in self._store.list_recent_frame_evidence(session_id, limit=100):
            if frame.frame_id == frame_id:
                return cached if cached is not None and cached.captured_at > frame.captured_at else frame
        if cached is not None:
            return cached
        try:
            batch = self._memory.fetch_observations(session_id, [frame_id])
        except Exception:
            return None
        return batch[0] if batch else None

    def _refresh_near_duplicate(
        self,
        session_id: UUID,
        previous: FrameEvidence,
        result: VisionResult,
    ) -> None:
        """Keep unchanged live scenes current without storing duplicate evidence."""
        current = result.evidence
        if current is None or current.captured_at <= previous.captured_at:
            return
        if not self._still_consented(session_id):
            self._count("discarded_after_withdrawal")
            raise ForbiddenError(
                "Camera consent was withdrawn during processing; the result was discarded.",
                error="consent_withdrawn",
            )
        # Similar images are not identical text or geometry. Every refreshed
        # field, including skipped/empty OCR, must describe the new capture.
        refreshed = current.model_copy(update={
            "frame_id": previous.frame_id, "clip_embedding_id": previous.clip_embedding_id,
        })
        store_updated = self._store.refresh_frame(refreshed)
        memory_updated = self._memory.refresh(
            refreshed,
            retention=self._retention,
            now=self._clock(),
        )
        if store_updated and memory_updated and result.preview_rgb is not None and self._vlm_frame_cache is not None:
            rgb, width, height = result.preview_rgb
            self._vlm_frame_cache.put(session_id, previous.frame_id, rgb, width, height,
                                      evidence=refreshed)
        if not store_updated or not memory_updated:
            logger.warning("near-duplicate freshness refresh missed stored evidence")

    def _state(self, session_id: UUID) -> _SessionState:
        state = self._sessions.get(session_id)
        if state is None:
            state = _SessionState()
            self._sessions[session_id] = state
            while len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)
        else:
            self._sessions.move_to_end(session_id)
        return state

    def _is_active(self, session_id: UUID) -> bool:
        try:
            return self._registry.get_session(session_id).status == "active"
        except Exception:  # noqa: BLE001 - unknown/purged session counts as inactive
            return False

    def _require_camera_consent(self, session_id: UUID) -> None:
        session = self._registry.get_session(session_id)
        if session.status != "active":
            raise ConflictError("Session is not active.", error="session_not_active")
        if not session.consent.camera:
            raise ForbiddenError("Camera consent is required to analyse frames.", error="consent_required")

    def _still_consented(self, session_id: UUID) -> bool:
        try:
            session = self._registry.get_session(session_id)
        except Exception:  # noqa: BLE001
            return False
        return session.status == "active" and session.consent.camera

    def _process(self, session_id, image_bytes, content_type, captured_at, run_ocr) -> VisionResult:
        session = self._registry.get_session(session_id)
        try:
            return process_session_frame(
                self._runtime.pipeline(),
                session_id=session_id,
                consent=session.consent,
                session_active=session.status == "active",
                captured_at=captured_at,
                image_bytes=image_bytes,
                declared_mime=content_type,
                should_continue=lambda: self._still_consented(session_id),
                run_ocr=run_ocr,
                on_current_frame=lambda result: self._publish_current(session_id, result),
            )
        except (ConsentRequired, ProcessingCancelled) as exc:
            self._count("cancelled_consent")
            raise ForbiddenError(
                "Camera consent was withdrawn or the session ended; the frame was discarded.",
                error="consent_withdrawn",
            ) from exc

    def _store_if_still_consented(self, session_id: UUID, result: VisionResult) -> bool:
        if result.evidence is None:
            return False
        session = self._registry.get_session(session_id)
        if session.status != "active" or not session.consent.camera:
            self._count("discarded_after_withdrawal")
            raise ForbiddenError(
                "Camera consent was withdrawn during processing; the result was discarded.",
                error="consent_withdrawn",
            )
        try:
            if result.evidence.session_id != session_id:
                raise VisualMemoryRefused("Frame evidence does not belong to this session.")
            cached = self._vlm_frame_cache.get(session_id, result.evidence.frame_id) if self._vlm_frame_cache else None
            evidence = self._retain_same_capture_ocr(result.evidence, cached.evidence if cached else None)
            existing = self._memory.fetch_observations(session_id, [evidence.frame_id])
            if existing and existing[0].captured_at == evidence.captured_at:
                self._memory.refresh(evidence, retention=self._retention, now=self._clock())
                self._store.refresh_frame(evidence)
                return True
            persist_frame_metadata(
                store=self._store,
                memory=self._memory,
                evidence=evidence,
                expected_session_id=session_id,
                consent=session.consent,
                session_active=True,
                retention=self._retention,
                now=self._clock(),
            )
        except VisualMemoryRefused:
            self._count("memory_refused")
            return False
        return True

    def runtime_status(self):
        return self._runtime.status()

    def metrics(self) -> dict:
        """Content-free counters and latency aggregates (no IDs, text or bytes)."""
        stats = getattr(self._runtime, "latency", None)
        now = self._clock()
        with self._lock:
            sessions = list(self._sessions)
            active = [s for s in self._sessions.values() if s.in_flight]
            flow = {
                **self._last_processing,
                "newest_preview_capture_age_seconds": (
                    (now - self._last_preview_capture_at).total_seconds()
                    if self._last_preview_capture_at is not None else None
                ),
                "in_flight": len(active),
                "oldest_in_flight_capture_age_seconds": max(
                    ((now - s.in_flight_captured_at).total_seconds() for s in active), default=None,
                ),
                "oldest_processing_seconds": max(
                    ((now - s.processing_started_at).total_seconds() for s in active), default=None,
                ),
            }
        captures = [f.captured_at for sid in sessions
                    for f in self._store.list_recent_frame_evidence(sid, limit=1)]
        flow["newest_observation_capture_age_seconds"] = (
            (now - max(captures)).total_seconds() if captures else None
        )
        counters = dict(self.counters)
        for key in ("current_frame_waits", "current_frame_wait_completed", "current_frame_wait_timeout",
                    "accepted", "completed_detection", "completed_ocr", "completed_embedding",
                    "duplicate", "near_duplicate", "quality_flagged", "rejected_quality", "rejected_rate_limit"):
            counters.setdefault(key, 0)
        return {
            "counters": counters,
            "analysis_throughput_per_second": counters.get("completed_detection", 0) / max(0.001, self._monotonic() - self._started_monotonic),
            "seconds_since_completed_analysis": (now-self._last_completed_analysis_at).total_seconds()
                if self._last_completed_analysis_at is not None else None,
            "inference_gate": GATE.stats(),
            "latency": stats.snapshot() if stats is not None else {},
            "tracked_sessions": len(self._sessions),
            "frame_flow": flow,
        }
