"""Independent PostgreSQL visual TTL cleanup; never expires sessions or Q&A."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class VisualMemoryCleanupWorker:
    def __init__(self, memory, *, interval_seconds: float = 5, clock=None) -> None:
        self._memory = memory
        self._interval = interval_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._stop = asyncio.Event()
        self._task = None
        self.runs = 0
        self.failures = 0

    async def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                await asyncio.to_thread(self._memory.purge_expired, self._clock())
                self.runs += 1
            except Exception:  # no connection strings or evidence in logs
                self.failures += 1
                logger.error("visual-memory retention cleanup failed")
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
