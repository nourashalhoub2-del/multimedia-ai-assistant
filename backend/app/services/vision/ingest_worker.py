"""Background frame-ingest worker (Task 38).

Bounded asyncio queue + thread-pool execution so HTTP/signalling paths return
without blocking on vision inference. Mirrors ``SessionCleanupWorker`` (no new
scheduler dependency).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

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


@dataclass
class FrameIngestWorkerStats:
    submitted: int = 0
    processed: int = 0
    dropped_queue_full: int = 0
    failures: int = 0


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

    async def _run_job(self, job: FrameIngestJob) -> bool:
        try:
            outcome = await asyncio.to_thread(
                self._ingestion.ingest,
                session_id=job.session_id,
                image_bytes=job.image_bytes,
                content_type=job.content_type,
                captured_at=job.captured_at,
                run_ocr=job.run_ocr,
            )
            return outcome.stored
        except ImageValidationError:
            return False
        except Exception:  # noqa: BLE001
            self.stats.failures += 1
            logger.warning("frame ingest worker: job failed (no content logged)")
            return False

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

    async def stop(self, *, drain_timeout: float = 5.0) -> None:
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
