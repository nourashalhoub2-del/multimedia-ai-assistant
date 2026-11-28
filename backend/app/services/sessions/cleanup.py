"""Periodic expiration cleanup for the session registry.

Deletes only session *metadata* (session row, consent record, credential hashes)
whose purge_after has passed, via ``SessionRegistry.purge_expired``. It never
touches frames, history, evidence or any media: this module deliberately has no
access to the frame/history store (that purge is decision D9).

Logs contain counts only (no session IDs, tokens or consent content).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from app.services.sessions.registry import SessionRegistry
from app.db.worker import drained_thread_call

# Called with the room names of sessions that expired in a run. Kept as a plain
# callback so this module never imports LiveKit, storage or vision code.
ExpiredRoomsHandler = Callable[[tuple[str, ...]], None]
AfterRunHandler = Callable[[tuple[UUID, ...]], object]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CleanupRunResult:
    purged_sessions: int
    purged_credentials: int
    newly_expired: int
    remaining_due: int
    batches: int


class SessionCleanupWorker:
    def __init__(
        self,
        registry: SessionRegistry,
        *,
        retention_seconds: int,
        interval_seconds: float,
        batch_limit: int,
        max_batches_per_run: int = 10,
        on_expired_rooms: ExpiredRoomsHandler | None = None,
        after_run: AfterRunHandler | None = None,
    ) -> None:
        if retention_seconds < 0:
            raise ValueError("retention_seconds must be >= 0")
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be > 0")
        if batch_limit < 1 or max_batches_per_run < 1:
            raise ValueError("batch_limit and max_batches_per_run must be >= 1")
        self._registry = registry
        self._on_expired_rooms = on_expired_rooms
        # Optional hook (e.g. frame-ingestion sweep of derived evidence). Failures
        # are counted and never stop session cleanup.
        self._after_run = after_run
        self.after_run_failures = 0
        self.expired_room_handler_failures = 0
        self._retention = retention_seconds
        self._interval = interval_seconds
        self._batch_limit = batch_limit
        self._max_batches = max_batches_per_run
        self._task: asyncio.Task[None] | None = None
        self.runs = 0
        self.failures = 0

    def run_once(self) -> CleanupRunResult:
        """Purge in bounded batches until nothing is due or the batch cap is hit."""
        purged = credentials = expired = batches = 0
        remaining = 0
        purged_session_ids: list[UUID] = []
        while batches < self._max_batches:
            result = self._registry.purge_expired(
                retention_seconds=self._retention, batch_limit=self._batch_limit
            )
            batches += 1
            purged += result.purged_sessions
            credentials += result.purged_credentials
            expired += result.newly_expired
            purged_session_ids.extend(result.purged_session_ids)
            self._close_expired_rooms(result.expired_rooms)
            remaining = result.remaining_due
            if remaining == 0:
                break
        self.runs += 1
        if self._after_run is not None:
            try:
                self._after_run(tuple(purged_session_ids))
            except Exception:  # noqa: BLE001 - no content logged
                self.after_run_failures += 1
                logger.error("session cleanup: after-run hook failed")
        if purged or expired:
            logger.info(
                "session cleanup: purged_sessions=%d purged_credentials=%d "
                "newly_expired=%d remaining_due=%d",
                purged,
                credentials,
                expired,
                remaining,
            )
        return CleanupRunResult(purged, credentials, expired, remaining, batches)

    def _close_expired_rooms(self, rooms: tuple[str, ...]) -> None:
        """Hand expired sessions' rooms to the handler (outside the registry lock)."""
        if self._on_expired_rooms is None or not rooms:
            return
        try:
            self._on_expired_rooms(rooms)
        except Exception:  # noqa: BLE001 - cleanup must continue; no room names logged
            self.expired_room_handler_failures += 1
            logger.error("session cleanup: expired-room handler failed")

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            try:
                await drained_thread_call(self.run_once)
            except Exception:  # noqa: BLE001 - keep the worker alive; log without content
                self.failures += 1
                logger.error("session cleanup run failed")

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.running:
            raise RuntimeError("session cleanup worker already running")
        self._task = asyncio.get_running_loop().create_task(
            self._loop(), name="session-cleanup"
        )

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
