"""LiveKit stream consumer / frame sampler (Task 27).

Architecture:
  * **In-process path (implemented):** ``LiveKitFrameSampler`` receives frames from a
    ``VideoTrackSource`` port (fake in CI), validates session/room/identity via
    ``SessionRegistry.media_snapshot``, then calls ``FrameIngestionService.ingest()``.
    This matches Task 26 authorization and consent without exposing ``INTERNAL_API_KEY``
    to mobile clients (worker runs server-side only).
  * **RTC subscription path:** ``room_subscriber.py`` joins assist rooms and feeds frames
    through ``RtcVideoTrackSource`` when ``livekit`` is installed and the coordinator is active.

Sampling defaults to 1 FPS. OCR uses a slower cadence so CPU inference cannot
build an unbounded live-video backlog.
"""

from __future__ import annotations

import logging
import asyncio
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.core.datetime_utils import utc_now
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.services.livekit.session_binding import (
    resolve_session_room,
    verify_publisher_identity,
)
from app.services.sessions.registry import SessionRegistry
from app.services.vision.image_validation import ImageValidationError
from app.services.vision.ingest_worker import FrameIngestJob, FrameIngestWorker
from app.services.vision.ingestion import FrameIngestionService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class VideoFramePacket:
    """One sampled video frame from a publisher track (pixels only in memory)."""

    image_bytes: bytes
    content_type: str
    captured_at: datetime


@dataclass(frozen=True)
class StreamSubscription:
    """Binding established before any frame is accepted (not authorization by itself)."""

    room_name: str
    participant_identity: str
    session_id: UUID


class VideoTrackSource:
    """Port: pushes frames into the sampler (LiveKit RTC adapter implements this elsewhere)."""

    def start(self, sink: Callable[[VideoFramePacket], None]) -> None: ...

    def stop(self) -> None: ...


@dataclass
class SamplerLimits:
    sample_interval_ms: int = 1000
    queue_max: int = 1
    ocr_interval_ms: int = 5000

    def __post_init__(self) -> None:
        if not (1000 <= self.sample_interval_ms <= 60_000):
            raise ValueError("sample_interval_ms must be between 1000 and 60000 (at most 1 FPS).")
        if self.queue_max < 1 or self.queue_max > 32:
            raise ValueError("queue_max must be between 1 and 32")
        if not (self.sample_interval_ms <= self.ocr_interval_ms <= 60_000):
            raise ValueError("ocr_interval_ms must be between sample_interval_ms and 60000")


@dataclass
class SamplerMetrics:
    received: int = 0
    sampled: int = 0
    dropped_queue_full: int = 0
    dropped_rate_limit: int = 0
    dropped_invalid: int = 0
    processed_ok: int = 0
    processed_failed: int = 0


@dataclass
class _SessionSamplerState:
    subscription: StreamSubscription | None = None
    last_sample_monotonic: float = 0.0
    last_ocr_monotonic: float | None = None
    last_preview_monotonic: float | None = None
    pending: int = 0


class LiveKitFrameSampler:
    """Bounded, consent-aware sampler → ``FrameIngestionService``."""

    def __init__(
        self,
        *,
        registry: SessionRegistry,
        ingestion: FrameIngestionService,
        limits: SamplerLimits,
        ingest_worker: FrameIngestWorker | None = None,
        analysis_interval_ms: int | None = None,
        clock: Callable[[], datetime] = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._registry = registry
        self._ingestion = ingestion
        self._worker = ingest_worker
        self._limits = limits
        self._analysis_interval = max(limits.sample_interval_ms, analysis_interval_ms or 0) / 1000.0
        self._clock = clock
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._sessions: dict[UUID, _SessionSamplerState] = {}
        self.metrics = SamplerMetrics()

    def bind_subscription(self, room_name: str, participant_identity: str) -> StreamSubscription:
        """Validate room/identity and attach sampler to the session (call before frames)."""
        parsed = resolve_session_room(self._registry, room_name)
        verify_publisher_identity(parsed.session_id, participant_identity)
        sub = StreamSubscription(
            room_name=room_name,
            participant_identity=participant_identity,
            session_id=parsed.session_id,
        )
        with self._lock:
            self._sessions[parsed.session_id] = _SessionSamplerState(subscription=sub)
        return sub

    def unbind(self, session_id: UUID) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def _still_consented(self, session_id: UUID) -> bool:
        try:
            snap = self._registry.media_snapshot(session_id)
        except Exception:  # noqa: BLE001
            return False
        return snap.consent.camera and snap.consent.live_stream

    def on_video_frame(self, subscription: StreamSubscription, packet: VideoFramePacket) -> None:
        ocr_interval_ms = self._prepare_frame(subscription, packet)
        if ocr_interval_ms is not None:
            self._submit_frame(subscription, packet, ocr_interval_ms)

    async def on_video_frame_async(self, subscription: StreamSubscription, packet: VideoFramePacket) -> None:
        # PostgreSQL ownership waits must not freeze HTTP or LiveKit signalling.
        # Keep asyncio worker queue operations on the delivery loop after validation.
        ocr_interval_ms = await asyncio.to_thread(self._prepare_frame, subscription, packet)
        if ocr_interval_ms is not None:
            self._submit_frame(subscription, packet, ocr_interval_ms)

    def _prepare_frame(self, subscription: StreamSubscription, packet: VideoFramePacket) -> int | None:
        self.metrics.received += 1
        if not packet.image_bytes or len(packet.image_bytes) < 16:
            self.metrics.dropped_invalid += 1
            return
        session_id = subscription.session_id
        if subscription.session_id != session_id:
            self.metrics.dropped_invalid += 1
            raise ForbiddenError("Frame subscription session mismatch.", error="forbidden")
        try:
            resolve_session_room(self._registry, subscription.room_name)
            verify_publisher_identity(session_id, subscription.participant_identity)
        except (ForbiddenError, UnauthorizedError):
            self.metrics.dropped_invalid += 1
            return
        if not self._still_consented(session_id):
            self.metrics.dropped_invalid += 1
            return

        # B4: while a sign is likely (wall-like box, recent sign keyword), read text on
        # every analysed frame instead of every ocr_interval_ms.
        wants_ocr = getattr(self._ingestion, "wants_ocr", None)
        ocr_interval_ms = self._limits.ocr_interval_ms
        if callable(wants_ocr) and wants_ocr(session_id):
            ocr_interval_ms = self._limits.sample_interval_ms
        return ocr_interval_ms

    def _submit_frame(self, subscription: StreamSubscription, packet: VideoFramePacket, ocr_interval_ms: int) -> None:
        session_id = subscription.session_id
        now = self._monotonic()
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None or state.subscription != subscription:
                self.metrics.dropped_invalid += 1
                return
            publish_preview = (state.last_preview_monotonic is None or
                               now - state.last_preview_monotonic >= self._limits.sample_interval_ms / 1000.0)
            if publish_preview:
                state.last_preview_monotonic = now
        submit_preview = getattr(self._worker, "submit_preview", None)
        if publish_preview and callable(submit_preview):
            submit_preview(FrameIngestJob(session_id, packet.image_bytes, packet.content_type,
                                          packet.captured_at, False))
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None or state.subscription != subscription:
                self.metrics.dropped_invalid += 1
                return
            if now - state.last_sample_monotonic < self._analysis_interval:
                self.metrics.dropped_rate_limit += 1
                return
            if state.pending >= self._limits.queue_max and not callable(getattr(self._worker, "submit_live", None)):
                self.metrics.dropped_queue_full += 1
                return
            state.last_sample_monotonic = now
            previous_ocr_monotonic = state.last_ocr_monotonic
            run_ocr = (
                state.last_ocr_monotonic is None
                or now - state.last_ocr_monotonic >= ocr_interval_ms / 1000.0
            )
            if run_ocr:
                state.last_ocr_monotonic = now
            state.pending += 1
        self.metrics.sampled += 1
        if self._worker is not None:
            job = FrameIngestJob(
                session_id=session_id,
                image_bytes=packet.image_bytes,
                content_type=packet.content_type,
                captured_at=packet.captured_at,
                run_ocr=run_ocr,
            )
            submit = getattr(self._worker, "submit_live", self._worker.submit)
            if not submit(job):
                self.metrics.processed_failed += 1
                self.metrics.dropped_queue_full += 1
                with self._lock:
                    st = self._sessions.get(session_id)
                    if st is not None:
                        st.pending = max(0, st.pending - 1)
                        if run_ocr and st.last_ocr_monotonic == now:
                            st.last_ocr_monotonic = previous_ocr_monotonic
            return
        threading.Thread(
            target=self._ingest_frame,
            args=(session_id, packet, run_ocr),
            name=f"lk-sampler-{session_id}",
            daemon=True,
        ).start()

    def _ingest_frame(
        self, session_id: UUID, packet: VideoFramePacket, run_ocr: bool
    ) -> None:
        try:
            outcome = self._ingestion.ingest(
                session_id=session_id,
                image_bytes=packet.image_bytes,
                content_type=packet.content_type,
                captured_at=packet.captured_at,
                run_ocr=run_ocr,
            )
            if outcome.stored:
                self.metrics.processed_ok += 1
            else:
                self.metrics.processed_failed += 1
        except ImageValidationError:
            self.metrics.processed_failed += 1
        except Exception:  # noqa: BLE001 - isolate sampling failures per frame
            self.metrics.processed_failed += 1
            logger.warning("livekit sampler: ingest failed for session (no content logged)")
        finally:
            with self._lock:
                st = self._sessions.get(session_id)
                if st is not None:
                    st.pending = max(0, st.pending - 1)
                    if run_ocr:
                        st.last_ocr_monotonic = self._monotonic()

    def _on_worker_complete(self, job: FrameIngestJob, stored: bool) -> None:
        if job.superseded:
            pass  # replacement is neither model completion nor a processing failure
        elif stored:
            self.metrics.processed_ok += 1
        else:
            self.metrics.processed_failed += 1
        with self._lock:
            state = self._sessions.get(job.session_id)
            if state is not None:
                state.pending = max(0, state.pending - 1)
                if job.run_ocr and not job.superseded:
                    # Space slow OCR from completion. A start-based cadence
                    # runs OCR on every frame when inference exceeds 5 s,
                    # starving the intervening detection-only live captures.
                    state.last_ocr_monotonic = self._monotonic()


class InMemoryVideoTrackSource(VideoTrackSource):
    """Test double: replay frames on a background thread."""

    def __init__(self, frames: list[VideoFramePacket], *, interval_s: float = 0.2) -> None:
        self._frames = frames
        self._interval = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self, sink: Callable[[VideoFramePacket], None]) -> None:
        def run() -> None:
            for frame in self._frames:
                if self._stop.is_set():
                    break
                sink(frame)
                self._stop.wait(self._interval)

        self._thread = threading.Thread(target=run, name="fake-video-track", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
