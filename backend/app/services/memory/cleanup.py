"""Independent PostgreSQL visual TTL cleanup; never expires sessions or Q&A."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from app.db.worker import drained_thread_call

logger = logging.getLogger(__name__)


class VisualMemoryCleanupWorker:
    def __init__(self, memory, *, interval_seconds: float = 5, clock=None, images=None) -> None:
        self._memory = memory
        self._interval = interval_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._stop = asyncio.Event()
        self._task = None
        self._images = images
        self.runs = 0
        self.failures = 0
        self.rows_purged = 0
        self.images_cleared = 0
        self.lock_timeouts = 0

    def metrics(self):
        return dict(runs=self.runs, failures=self.failures, rows_purged=self.rows_purged,
                    images_cleared=self.images_cleared, lock_timeouts=self.lock_timeouts,
                    running=self._task is not None and not self._task.done())

    async def _loop(self) -> None:
        while not self._stop.is_set():
            complete = True
            for target, count in ((self._memory, "rows_purged"), (self._images, "images_cleared")):
                if target is None:
                    continue
                try:
                    removed = await drained_thread_call(target.purge_expired, self._clock())
                    setattr(self, count, getattr(self, count) + removed)
                except Exception as exc:  # no connection strings or evidence in logs
                    complete = False
                    self.failures += 1
                    if isinstance(exc, TimeoutError) or getattr(exc, "sqlstate", None) in {"55P03", "57014"}:
                        self.lock_timeouts += 1
                    logger.error("visual-memory retention cleanup failed")
            if complete:
                self.runs += 1
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self._interval)
            except TimeoutError:
                pass

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop(), name="visual-memory-cleanup")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            await self._task  # drain in-flight SQL before closing its connection
