"""Background frame-ingest worker (Task 38).

Bounded asyncio queue + thread-pool execution so HTTP/signalling paths return
without blocking on vision inference. Mirrors ``SessionCleanupWorker`` (no new
scheduler dependency).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime
from uuid import UUID

from app.core.exceptions import (
    ConflictError, ForbiddenError, ServiceUnavailableError, TooManyRequestsError, UnauthorizedError,
)

from app.services.vision.image_validation import ImageValidationError
from app.services.vision.ingestion import FrameIngestionService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FrameIngestJob:
    session_id: UUID
    image_bytes: bytes
    content_type: str
    captured_at: datetime
    run_ocr: bool = True
    enqueued_at: float = 0.0
    superseded: bool = False


@dataclass
class FrameIngestWorkerStats:
    submitted: int = 0
    processed: int = 0
    dropped_queue_full: int = 0
    failures: int = 0
    rejected: int = 0
    rejection_details: dict[str, int] = field(default_factory=dict)
    failure_details: dict[str, int] = field(default_factory=dict)
    outcomes: dict[str, int] = field(default_factory=dict)
    preview_submitted: int = 0
    preview_replaced: int = 0
    preview_completed: int = 0
    preview_failed: int = 0
    replaced_waiting: int = 0
    queue_wait_ms: float = 0.0
    max_queue_wait_ms: float = 0.0


class FrameIngestWorker:
    def __init__(
        self,
        ingestion: FrameIngestionService,
        *,
        queue_max: int = 32,
        on_complete: Callable[[FrameIngestJob, bool], None] | None = None,
    ) -> None:
        if queue_max < 1:
            raise ValueError("queue_max must be >= 1")
        self._ingestion = ingestion
        self._queue: asyncio.Queue[FrameIngestJob | None] = asyncio.Queue(maxsize=queue_max)
        self._on_complete = on_complete
        self._task: asyncio.Task[None] | None = None
        self._preview_task: asyncio.Task[None] | None = None
        self._preview_pending: FrameIngestJob | None = None
        self._preview_ready = asyncio.Event()
        self.stats = FrameIngestWorkerStats()

    def submit(self, job: FrameIngestJob) -> bool:
        """Enqueue a job. Returns False when the queue is full (backpressure)."""
        try:
            self._queue.put_nowait(job)
            self.stats.submitted += 1
            return True
        except asyncio.QueueFull:
            self.stats.dropped_queue_full += 1
            return False

    def submit_preview(self, job: FrameIngestJob) -> None:
        # Latest-wins mailbox, at most one decoding + one waiting frame globally.
        self.stats.preview_submitted += 1
        if self._preview_pending is not None:
            self.stats.preview_replaced += 1
        self._preview_pending = job
        self._preview_ready.set()

    def submit_live(self, job: FrameIngestJob) -> bool:
        """Replace only this session's WAITING capture; never interrupt inference.

        Called on the sampler's event loop. Queue operations contain no awaits,
        so the worker cannot consume a half-rebuilt queue. Other sessions and
        the shutdown sentinel retain their place and bounded capacity.
        """
        waiting = []
        while not self._queue.empty():
            prior = self._queue.get_nowait()
            self._queue.task_done()
            waiting.append(prior)
        candidate = next((p for p in waiting if p is not None and p.session_id == job.session_id), None)
        if candidate is not None and candidate.captured_at >= job.captured_at:
            for prior in waiting:
                self._queue.put_nowait(prior)
            return False
        for prior in waiting:
            if prior is candidate and candidate is not None:
                self.stats.replaced_waiting += 1
                if self._on_complete is not None:
                    self._on_complete(replace(prior, superseded=True), False)
            else:
                self._queue.put_nowait(prior)
        return self.submit(replace(job, enqueued_at=time.monotonic(),
                                   run_ocr=job.run_ocr or bool(candidate and candidate.run_ocr)))

    async def _preview_loop(self) -> None:
        while True:
            await self._preview_ready.wait()
            self._preview_ready.clear()
            job, self._preview_pending = self._preview_pending, None
            if job is None:
                continue
            try:
                await asyncio.to_thread(
                    self._ingestion.preview_ingest, session_id=job.session_id,
                    image_bytes=job.image_bytes, content_type=job.content_type,
                    captured_at=job.captured_at,
                )
                self.stats.preview_completed += 1
            except Exception:  # noqa: BLE001 - bad preview never stops the live lane
                self.stats.preview_failed += 1
                logger.debug("frame preview unavailable (no content logged)")

    async def _run_job(self, job: FrameIngestJob) -> bool:
        waited = max(0.0, (time.monotonic() - job.enqueued_at) * 1000) if job.enqueued_at else 0.0
        self.stats.queue_wait_ms = waited
        self.stats.max_queue_wait_ms = max(waited, self.stats.max_queue_wait_ms)
        note = getattr(self._ingestion, "note_queue_wait", None)
        if callable(note):
            note(job.session_id, waited)
        try:
            outcome = await asyncio.to_thread(
                self._ingestion.ingest,
                session_id=job.session_id,
                image_bytes=job.image_bytes,
                content_type=job.content_type,
                captured_at=job.captured_at,
                run_ocr=job.run_ocr,
            )
            status = outcome.status if outcome.status in {"complete", "partial", "unavailable", "duplicate"} else "other"
            self.stats.outcomes[status] = self.stats.outcomes.get(status, 0) + 1
            return outcome.stored
        except ImageValidationError as exc:
            self._record_rejection("validation", exc, exc.reason)
            return False
        except (TooManyRequestsError, ServiceUnavailableError, ForbiddenError, UnauthorizedError, ConflictError) as exc:
            # These are admission/lifecycle decisions, not model crashes. Keep
            # consent and capacity checks enforced; never retry old pixels here.
            reason = getattr(exc, "error", "other")
            if isinstance(exc, ServiceUnavailableError) and reason != "frame_backpressure":
                self._record_failure(exc)
                return False
            allowed = {"frame_rate_limited", "frame_sampling_interval", "frame_in_flight", "frame_backpressure",
                       "consent_required", "consent_withdrawn", "session_not_active", "unauthorized", "forbidden"}
            reason = reason if reason in allowed else "other"
            stage = "admission" if reason.startswith("frame_") else "session"
            self._record_rejection(stage, exc, reason)
            return False
        except Exception as exc:  # noqa: BLE001
            self._record_failure(exc)
            return False

    def _record_failure(self, exc: Exception) -> None:
        self.stats.failures += 1
        stage = getattr(exc, "_frame_ingest_stage", "processing")
        if stage not in {"processing", "duplicate_refresh", "storage", "preview_cache"}:
            stage = "processing"
        kind = type(exc).__name__
        key = f"{stage}:{kind}"
        # Bound diagnostic cardinality; never include exception messages.
        if key not in self.stats.failure_details and len(self.stats.failure_details) >= 32:
            key = "other"
        self.stats.failure_details[key] = self.stats.failure_details.get(key, 0) + 1
        logger.warning("frame ingest worker: job failed stage=%s exception=%s", stage, kind)

    def _record_rejection(self, stage: str, exc: Exception, reason: str) -> None:
        self.stats.rejected += 1
        key = f"{stage}:{type(exc).__name__}:{reason}"
        if key not in self.stats.rejection_details and len(self.stats.rejection_details) >= 32:
            key = "other"
        self.stats.rejection_details[key] = self.stats.rejection_details.get(key, 0) + 1

    async def _loop(self) -> None:
        while True:
            job = await self._queue.get()
            if job is None:
                self._queue.task_done()
                break
            ok = await self._run_job(job)
            self.stats.processed += 1
            self._queue.task_done()
            if self._on_complete is not None:
                try:
                    self._on_complete(job, ok)
                except Exception:  # noqa: BLE001
                    pass

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.running:
            raise RuntimeError("frame ingest worker already running")
        self._task = asyncio.get_running_loop().create_task(self._loop(), name="frame-ingest-worker")
        self._preview_task = asyncio.create_task(self._preview_loop(), name="frame-preview-worker")

    async def stop(self, *, drain_timeout: float = 5.0) -> None:
        if self._preview_task is not None:
            self._preview_task.cancel()
            try:
                await self._preview_task
            except asyncio.CancelledError:
                pass
            self._preview_task = None
        self._preview_pending = None
        task, self._task = self._task, None
        if task is None:
            return
        try:
            await asyncio.wait_for(self._queue.put(None), timeout=drain_timeout)
        except asyncio.TimeoutError:
            task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
