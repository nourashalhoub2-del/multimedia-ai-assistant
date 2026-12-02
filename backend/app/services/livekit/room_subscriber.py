"""Async LiveKit room subscriber for mobile publisher video (Task 27)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Awaitable, Callable

from app.config import Settings
from app.services.livekit.rtc_token import create_sampler_join_token
from app.services.livekit.rtc_video_track import RtcVideoTrackSource
from app.services.livekit.stream_consumer import LiveKitStreamConsumer
from app.services.sessions.registry import SessionRegistry

logger = logging.getLogger(__name__)

RoomFactory = Callable[[], Any]


def _is_room_not_found(error: Exception) -> bool:
    """Recognize LiveKit join failures without logging server error content."""
    status = getattr(error, "status_code", getattr(error, "status", None))
    code = getattr(error, "code", None)
    if status == 404 or code == 404 or str(code).casefold() in {"not_found", "notfound"}:
        return True
    message = str(error).casefold()
    return "requested room does not exist" in message or "room not found" in message


@dataclass(frozen=True)
class PublisherStreamTarget:
    room_name: str
    publisher_identity: str


class LiveKitRoomConnection:
    """One LiveKit room: subscribe to the mobile publisher video track only."""

    def __init__(
        self,
        *,
        settings: Settings,
        registry: SessionRegistry,
        consumer: LiveKitStreamConsumer,
        target: PublisherStreamTarget,
        loop: asyncio.AbstractEventLoop,
        room_factory: RoomFactory | None = None,
        video_track_source_factory: Callable[..., RtcVideoTrackSource] | None = None,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._consumer = consumer
        self._target = target
        self._loop = loop
        self._room_factory = room_factory or self._default_room_factory
        self._video_source_factory = video_track_source_factory or (
            lambda track: RtcVideoTrackSource(track=track, loop=loop)
        )
        self._room: Any | None = None
        self._active_source: RtcVideoTrackSource | None = None
        self._attached_identity: str | None = None
        self._shutting_down = False
        self._reconnect_attempts = 0

    @staticmethod
    def _default_room_factory() -> Any:
        from livekit import rtc

        return rtc.Room()

    async def connect(self) -> None:
        if self._shutting_down:
            return
        from livekit import rtc

        await self._detach_track()
        if self._room is not None:
            try:
                await self._room.disconnect()
            except Exception:  # noqa: BLE001
                pass
            self._room = None

        room = self._room_factory()
        self._room = room
        self._wire_handlers(room)
        url = self._settings.livekit_url.strip()
        ttl = timedelta(seconds=min(600, self._settings.livekit_token_ttl_seconds))
        token = create_sampler_join_token(self._settings, self._target.room_name, ttl=ttl)
        try:
            await room.connect(url, token)
        except rtc.ConnectError:
            logger.warning(
                "livekit rtc: room connect failed (room=%s)",
                self._target.room_name,
            )
            self._room = None
            raise
        self._reconnect_attempts = 0
        logger.info(
            "livekit rtc: connected for sampling (room=%s)",
            self._target.room_name,
        )

    def _wire_handlers(self, room: Any) -> None:
        from livekit import rtc

        target = self._target

        @room.on("track_subscribed")
        def on_track_subscribed(
            track: rtc.Track,
            publication: rtc.RemoteTrackPublication,
            participant: rtc.RemoteParticipant,
        ) -> None:
            if self._shutting_down or track.kind != rtc.TrackKind.KIND_VIDEO:
                return
            if participant.identity != target.publisher_identity:
                return
            asyncio.create_task(self._attach_track(track))

        @room.on("track_unsubscribed")
        def on_track_unsubscribed(
            track: rtc.Track,
            publication: rtc.RemoteTrackPublication,
            participant: rtc.RemoteParticipant,
        ) -> None:
            if participant.identity == target.publisher_identity and track.kind == rtc.TrackKind.KIND_VIDEO:
                asyncio.create_task(self._detach_track())

        @room.on("track_unpublished")
        def on_track_unpublished(
            publication: rtc.RemoteTrackPublication,
            participant: rtc.RemoteParticipant,
        ) -> None:
            if participant.identity == target.publisher_identity:
                asyncio.create_task(self._detach_track())

        @room.on("participant_disconnected")
        def on_participant_disconnected(participant: rtc.RemoteParticipant) -> None:
            if participant.identity == target.publisher_identity:
                asyncio.create_task(self._detach_track())

        @room.on("disconnected")
        def on_disconnected() -> None:
            if not self._shutting_down:
                asyncio.create_task(self._detach_track())

    async def _attach_track(self, track: Any) -> None:
        if self._shutting_down:
            return
        from app.services.livekit.session_binding import resolve_session_room

        try:
            resolve_session_room(self._registry, self._target.room_name)
        except Exception:  # noqa: BLE001
            await self._detach_track()
            return
        source = self._video_source_factory(track)
        try:
            self._consumer.attach(
                room_name=self._target.room_name,
                participant_identity=self._target.publisher_identity,
                source=source,
            )
        except Exception:  # noqa: BLE001
            source.stop()
            logger.warning("livekit rtc: attach to sampler failed (room=%s)", self._target.room_name)
            return
        self._active_source = source
        self._attached_identity = self._target.publisher_identity

    async def _detach_track(self) -> None:
        self._consumer.detach()
        if self._active_source is not None:
            self._active_source.stop()
            self._active_source = None
        self._attached_identity = None

    async def shutdown(self) -> None:
        self._shutting_down = True
        await self._detach_track()
        room = self._room
        self._room = None
        if room is not None:
            try:
                await room.disconnect()
            except Exception:  # noqa: BLE001
                logger.debug("livekit rtc: disconnect error")

    @property
    def room_name(self) -> str:
        return self._target.room_name


class LiveKitRtcCoordinator:
    """Schedules and manages room connections when publishers obtain tokens."""

    def __init__(
        self,
        *,
        settings: Settings,
        registry: SessionRegistry,
        consumer: LiveKitStreamConsumer,
        loop: asyncio.AbstractEventLoop | None = None,
        room_factory: RoomFactory | None = None,
        connection_factory: type[LiveKitRoomConnection] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._consumer = consumer
        self._loop = loop or asyncio.get_event_loop()
        self._room_factory = room_factory
        self._connection_factory = connection_factory or LiveKitRoomConnection
        self._sleep = sleep
        self._room_not_found_limit = settings.livekit_room_not_found_max_retries
        self._targets: dict[str, PublisherStreamTarget] = {}
        self._connections: dict[str, LiveKitRoomConnection] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._lock = asyncio.Lock()
        self._stopped = True

    def schedule_publisher(self, *, room_name: str, publisher_identity: str) -> None:
        if self._stopped:
            return
        target = PublisherStreamTarget(room_name=room_name, publisher_identity=publisher_identity)
        self._targets[room_name] = target
        self._loop.call_soon_threadsafe(lambda: asyncio.create_task(self._ensure_room(room_name)))

    def unschedule_room(self, room_name: str) -> None:
        self._targets.pop(room_name, None)
        self._loop.call_soon_threadsafe(lambda: asyncio.create_task(self._drop_room(room_name)))

    async def start(self) -> None:
        self._stopped = False

    async def stop(self) -> None:
        self._stopped = True
        for name in list(self._connections.keys()):
            await self._drop_room(name)
        self._targets.clear()

    async def _ensure_room(self, room_name: str) -> None:
        if self._stopped or room_name not in self._targets:
            return
        async with self._lock:
            if room_name in self._connections or room_name in self._tasks:
                return
            self._tasks[room_name] = asyncio.create_task(self._run_room(room_name))

    async def _run_room(self, room_name: str) -> None:
        target = self._targets.get(room_name)
        if target is None or self._stopped:
            self._tasks.pop(room_name, None)
            return
        connection = self._connection_factory(
            settings=self._settings,
            registry=self._registry,
            consumer=self._consumer,
            target=target,
            loop=self._loop,
            room_factory=self._room_factory,
        )
        self._connections[room_name] = connection
        backoff = 1.0
        consecutive_not_found = 0
        try:
            while not self._stopped and room_name in self._targets:
                current = await asyncio.to_thread(self._target_is_current, room_name)
                if current is False:
                    self._targets.pop(room_name, None)
                    break
                if current is None:
                    await self._sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)
                    continue
                try:
                    await connection.connect()
                except Exception as exc:  # noqa: BLE001
                    if room_name not in self._targets:
                        break
                    if _is_room_not_found(exc):
                        consecutive_not_found += 1
                        if consecutive_not_found >= self._room_not_found_limit:
                            logger.warning(
                                "livekit rtc: stopped joining missing room after %d attempts (room=%s)",
                                consecutive_not_found,
                                room_name,
                            )
                            break
                    else:
                        consecutive_not_found = 0
                    await self._sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)
                    continue
                consecutive_not_found = 0
                backoff = 1.0
                while not self._stopped and room_name in self._targets:
                    if await asyncio.to_thread(self._target_is_current, room_name) is False:
                        self._targets.pop(room_name, None)
                        break
                    room = connection._room  # noqa: SLF001
                    if room is None:
                        break
                    state = getattr(room, "connection_state", None)
                    from livekit import rtc

                    if state == rtc.ConnectionState.CONN_DISCONNECTED:
                        break
                    await self._sleep(1.0)
                if room_name not in self._targets:
                    break
                await connection._detach_track()
                await self._sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
        finally:
            await connection.shutdown()
            self._connections.pop(room_name, None)
            self._tasks.pop(room_name, None)

    def _target_is_current(self, room_name: str) -> bool | None:
        from app.services.livekit.session_binding import resolve_session_room

        try:
            resolve_session_room(self._registry, room_name)
        except TimeoutError:
            # Contention is not revocation. Retry validation; per-frame consent
            # checks still reject frames while SQL is unavailable.
            return None
        except Exception:  # noqa: BLE001 - inactive, withdrawn, stale or unknown
            return False
        return True

    async def _drop_room(self, room_name: str) -> None:
        self._targets.pop(room_name, None)
        task = self._tasks.pop(room_name, None)
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        connection = self._connections.pop(room_name, None)
        if connection is not None:
            await connection.shutdown()
