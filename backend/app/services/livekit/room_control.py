"""Server-side LiveKit room control (decision D6).

When a session ends, or the owner withdraws camera, microphone or live-stream
consent, every participant in the session's room must be disconnected: issued
LiveKit tokens stay valid until their TTL, and a participant who is already
connected stays connected even after the token expires.

Design (docs/livekit-room-control-design.md):
  * close = RoomService.DeleteRoom("assist-{session_id}"), which disconnects
    every participant. NOT_FOUND counts as success (no room means nobody is
    connected);
  * only server-derived names matching ``assist-<uuid4>`` are accepted
    (session isolation). Anything else is refused before any network call;
  * every call has a hard timeout. Retryable failures (timeout, network, 5xx,
    malformed response) and rejected credentials go into a bounded retry queue
    drained by ``RoomClosureRetryWorker``;
  * ``ensure_room`` creates the room (bounded participants) just before a token
    is issued, so a LiveKit server configured with ``room.auto_create: false``
    cannot be rejoined after a close with an old token;
  * logs never include room names or server messages, because both embed the
    session id.

Implementations:
  * ``NoLiveKitRoomController`` (default): no network calls. Safe ONLY while
    MEDIA_STREAMING_ENABLED=false.
  * ``LiveKitRoomController``: real client logic. Unit-tested with fakes only.
    It has NOT been tested against a real LiveKit server; until it is, room
    revocation must not be described as working (D6 stays open).
"""

from __future__ import annotations

import asyncio
import logging
import re
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from app.core.datetime_utils import utc_now
from app.services.sessions.registry import media_consent_withdrawn  # re-exported

logger = logging.getLogger(__name__)

CloseReason = Literal["session_ended", "session_expired", "consent_withdrawn"]
FailureKind = Literal[
    "invalid_room",
    "timeout",
    "unauthenticated",
    "unavailable",
    "bad_response",
    "event_loop",
    "room_retired",
]

# assist-<uuid4> (generation 0) or assist-<uuid4>-g<n> (n >= 1, no leading zero)
_ROOM_NAME = re.compile(
    r"^assist-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
    r"(-g[1-9][0-9]{0,5})?(-raw|-view)?$"
)
_AUTH_CODES = frozenset({"unauthenticated", "permission_denied"})
_NOT_FOUND = "not_found"
_ALREADY_EXISTS = "already_exists"


class RoomControlError(Exception):
    """Room control failed. The message never contains room names or server text."""

    def __init__(self, kind: FailureKind, *, retryable: bool) -> None:
        self.kind = kind
        self.retryable = retryable
        super().__init__(f"livekit room control failed: {kind}")


class RoomController(Protocol):
    configured: bool

    def close_room(self, room_name: str, *, reason: CloseReason) -> None: ...

    def ensure_room(self, room_name: str) -> None: ...


class NoLiveKitRoomController:
    """No server-side LiveKit control configured (no network calls)."""

    configured = False

    def __init__(self) -> None:
        self.skipped = 0

    def close_room(self, room_name: str, *, reason: CloseReason) -> None:
        self.skipped += 1
        logger.info("livekit room close skipped (no room controller): reason=%s", reason)

    def ensure_room(self, room_name: str) -> None:
        return None


# ----- LiveKit server adapter port ---------------------------------------------


class RoomServiceClient(Protocol):
    """Narrow async port over LiveKit RoomService (one instance per call)."""

    async def delete_room(self, room_name: str) -> None: ...

    async def create_room(self, room_name: str, *, max_participants: int, empty_timeout: int) -> None: ...

    async def aclose(self) -> None: ...


class LiveKitApiRoomService:
    """Adapter over the installed ``livekit-api`` package (no new dependency).

    NOT verified against a real LiveKit server. Created inside the event loop that
    uses it (aiohttp sessions are loop-bound) and closed after each call.
    """

    def __init__(self, url: str, api_key: str, api_secret: str, *, timeout_seconds: float) -> None:
        import aiohttp
        from livekit import api

        self._api = api.LiveKitAPI(
            url, api_key, api_secret, timeout=aiohttp.ClientTimeout(total=timeout_seconds)
        )
        self._proto = api

    async def delete_room(self, room_name: str) -> None:
        await self._api.room.delete_room(self._proto.DeleteRoomRequest(room=room_name))

    async def create_room(self, room_name: str, *, max_participants: int, empty_timeout: int) -> None:
        await self._api.room.create_room(
            self._proto.CreateRoomRequest(
                name=room_name, max_participants=max_participants, empty_timeout=empty_timeout
            )
        )

    async def aclose(self) -> None:
        await self._api.aclose()


def classify_failure(
    exc: BaseException, success_codes: frozenset[str] = frozenset({_NOT_FOUND})
) -> tuple[FailureKind, bool] | None:
    """Map a client exception to (kind, retryable). ``None`` means 'treat as success'.

    ``success_codes`` are LiveKit (Twirp) codes that mean the desired end state
    already holds: NOT_FOUND for delete, ALREADY_EXISTS for create.
    """
    code = getattr(exc, "code", None)
    if isinstance(code, str):
        code = code.lower()
        if code in success_codes:
            return None
        if code in _AUTH_CODES:
            return ("unauthenticated", False)
        return ("unavailable", True)
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return ("timeout", True)
    if isinstance(exc, (ValueError, KeyError)):  # e.g. non-JSON error body from a proxy
        return ("bad_response", True)
    return ("unavailable", True)


@dataclass
class _Pending:
    reason: CloseReason
    first_failed_at: datetime
    attempts: int
    last_failure: FailureKind
    next_attempt_at: datetime | None = None


@dataclass(frozen=True)
class RetryResult:
    attempted: int
    closed: int
    still_pending: int


class LiveKitRoomController:
    configured = True

    def __init__(
        self,
        client_factory: Callable[[], RoomServiceClient],
        *,
        timeout_seconds: float,
        max_pending: int = 1000,
        max_retired: int = 10_000,
        max_participants: int = 4,
        empty_timeout_seconds: int = 300,
        clock: Callable[[], datetime] = utc_now,
        retry_base_seconds: float = 0.0,
        retry_max_seconds: float = 900.0,
        max_retries_per_run: int = 50,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be > 0")
        if min(max_pending, max_retired, max_participants, empty_timeout_seconds) < 1:
            raise ValueError(
                "max_pending, max_retired, max_participants and empty_timeout_seconds must be >= 1"
            )
        self._factory = client_factory
        self._timeout = timeout_seconds
        self._max_pending = max_pending
        self._max_participants = max_participants
        self._empty_timeout = empty_timeout_seconds
        self._clock = clock
        # Retry boundaries: per-room exponential backoff (base * 2^(attempts-1),
        # capped) and a per-run cap, so an outage never turns into a tight loop
        # of network calls. Pending closes are never silently abandoned.
        self._retry_base = retry_base_seconds
        self._retry_max = retry_max_seconds
        self._max_per_run = max(1, max_retries_per_run)
        self._lock = threading.Lock()
        self._pending: OrderedDict[str, _Pending] = OrderedDict()
        # Tombstones: every room this controller was asked to close. Room names are
        # never reused (generations only increase; end is terminal), so a retired
        # room must never be created again, even after its close succeeded or its
        # pending entry was dropped on overflow. Bounded; the token route's atomic
        # re-check (api/v1/livekit.py) is the primary guard if one is evicted.
        self._max_retired = max_retired
        self._retired: OrderedDict[str, None] = OrderedDict()
        self.dropped_retired = 0
        self.dropped_pending = 0
        self.closed = 0

    # ----- helpers ----------------------------------------------------------

    @staticmethod
    def _require_valid_room(room_name: str) -> None:
        if not _ROOM_NAME.fullmatch(room_name):
            raise RoomControlError("invalid_room", retryable=False)

    def _run(
        self,
        operation: Callable[[RoomServiceClient], object],
        success_codes: frozenset[str] = frozenset({_NOT_FOUND}),
    ) -> None:
        """Run one client call with a hard timeout, from a thread without an event loop."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:  # never block a running event loop with asyncio.run
            raise RoomControlError("event_loop", retryable=True)

        async def call() -> None:
            client = self._factory()
            try:
                await asyncio.wait_for(operation(client), timeout=self._timeout)
            finally:
                try:
                    await client.aclose()
                except Exception:  # noqa: BLE001 - closing must not mask the result
                    pass

        try:
            asyncio.run(call())
        except RoomControlError:
            raise
        except Exception as exc:  # noqa: BLE001 - classified below
            outcome = classify_failure(exc, success_codes)
            if outcome is None:
                return
            kind, retryable = outcome
            raise RoomControlError(kind, retryable=retryable) from None

    def _queue(self, room_name: str, reason: CloseReason, kind: FailureKind) -> None:
        with self._lock:
            entry = self._pending.get(room_name)
            if entry is None:
                if len(self._pending) >= self._max_pending:
                    self._pending.popitem(last=False)
                    self.dropped_pending += 1
                entry = _Pending(reason, self._clock(), 1, kind)
                self._pending[room_name] = entry
            else:
                entry.attempts += 1
                entry.last_failure = kind
            delay = min(self._retry_max, self._retry_base * (2 ** (entry.attempts - 1)))
            entry.next_attempt_at = self._clock() + timedelta(seconds=delay)

    # ----- public API -------------------------------------------------------

    def _retire(self, room_name: str) -> None:
        with self._lock:
            if room_name in self._retired:
                self._retired.move_to_end(room_name)
                return
            if len(self._retired) >= self._max_retired:
                self._retired.popitem(last=False)
                self.dropped_retired += 1
            self._retired[room_name] = None

    def close_room(self, room_name: str, *, reason: CloseReason) -> None:
        self._require_valid_room(room_name)
        # Retire BEFORE the network call: a failed or slow close must never leave a
        # window in which ensure_room could re-create the room.
        self._retire(room_name)
        try:
            self._run(lambda client: client.delete_room(room_name))
        except RoomControlError as exc:
            # Credential errors are queued too: an operator fix plus retry must
            # still disconnect participants. They are not dropped silently.
            self._queue(room_name, reason, exc.kind)
            raise
        with self._lock:
            self._pending.pop(room_name, None)
            self.closed += 1

    def ensure_room(self, room_name: str) -> None:
        """Create the room right before a token is issued (requires auto_create: false)."""
        self._require_valid_room(room_name)
        with self._lock:
            if room_name in self._retired:
                # Closed (or closing) rooms are never re-opened, whatever the close outcome.
                raise RoomControlError("room_retired", retryable=False)
            if room_name in self._pending:
                # Defensive: pending implies retired unless the tombstone was evicted.
                raise RoomControlError("unavailable", retryable=True)
        self._run(
            lambda client: client.create_room(
                room_name,
                max_participants=self._max_participants,
                empty_timeout=self._empty_timeout,
            ),
            success_codes=frozenset({_ALREADY_EXISTS}),
        )

    def retry_pending(self) -> RetryResult:
        now = self._clock()
        with self._lock:
            rooms = [
                (name, entry) for name, entry in self._pending.items()
                if entry.next_attempt_at is None or entry.next_attempt_at <= now
            ][: self._max_per_run]
        closed = 0
        for room_name, entry in rooms:
            try:
                self._run(lambda client, name=room_name: client.delete_room(name))
            except RoomControlError as exc:
                self._queue(room_name, entry.reason, exc.kind)
                continue
            with self._lock:
                self._pending.pop(room_name, None)
                self.closed += 1
            closed += 1
        with self._lock:
            remaining = len(self._pending)
        if rooms:
            logger.info(
                "livekit room close retry: attempted=%d closed=%d still_pending=%d",
                len(rooms),
                closed,
                remaining,
            )
        return RetryResult(attempted=len(rooms), closed=closed, still_pending=remaining)

    def is_retired(self, room_name: str) -> bool:
        with self._lock:
            return room_name in self._retired

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    def pending_failure_kinds(self) -> dict[str, int]:
        """Counts by failure kind (no room names), for status reporting."""
        with self._lock:
            counts: dict[str, int] = {}
            for entry in self._pending.values():
                counts[entry.last_failure] = counts.get(entry.last_failure, 0) + 1
            return counts


class RoomClosureRetryWorker:
    """Periodically retries queued room closures (counts-only logging)."""

    def __init__(
        self,
        controller: LiveKitRoomController,
        *,
        interval_seconds: float,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be > 0")
        self._controller = controller
        self._interval = interval_seconds
        # Injectable so tests drive the loop tick by tick instead of racing real time.
        self._sleep = sleep
        self._task: asyncio.Task[None] | None = None
        self.failures = 0

    async def _loop(self) -> None:
        while True:
            await self._sleep(self._interval)
            try:
                await asyncio.to_thread(self._controller.retry_pending)
            except Exception:  # noqa: BLE001
                self.failures += 1
                logger.error("livekit room close retry run failed")

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        if self.running:
            raise RuntimeError("room closure retry worker already running")
        self._task = asyncio.get_running_loop().create_task(self._loop(), name="livekit-room-retry")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


# ----- helpers used by the API layer -------------------------------------------


def close_expired_rooms(controller: RoomController, rooms: tuple[str, ...]) -> int:
    """Close rooms of naturally expired sessions; returns how many closed now.

    Failures are queued for retry by the controller and the rooms stay retired.
    """
    return sum(close_room_safely(controller, room, reason="session_expired") for room in rooms)


def close_room_safely(controller: RoomController, room_name: str, *, reason: CloseReason) -> bool:
    """Call the controller without letting a failure undo the server-side change.

    The session/consent change is already committed; failing the HTTP request would
    make the client believe consent was not withdrawn. Logs the failure kind only:
    never the room name, exception text or traceback (both can embed session ids).
    """
    try:
        controller.close_room(room_name, reason=reason)
        return True
    except RoomControlError as exc:
        logger.error("livekit room close failed: reason=%s kind=%s", reason, exc.kind)
        return False
    except Exception as exc:  # noqa: BLE001
        logger.error("livekit room close failed: reason=%s error=%s", reason, type(exc).__name__)
        return False
