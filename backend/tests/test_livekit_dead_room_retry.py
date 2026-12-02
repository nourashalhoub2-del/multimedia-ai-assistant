"""Bounded RTC subscriber retries for ended and missing LiveKit rooms."""

from __future__ import annotations

import asyncio

import pytest

from app.config import Settings
from app.schemas.sessions import ConsentInput
from app.services.livekit.room_subscriber import LiveKitRtcCoordinator
from app.services.livekit.session_binding import expected_publisher_identity


class RoomNotFound(Exception):
    status_code = 404


class StubConnection:
    calls = 0
    failures_remaining = 0

    def __init__(self, **_kwargs) -> None:
        self._room = None

    async def connect(self) -> None:
        type(self).calls += 1
        if type(self).failures_remaining:
            type(self).failures_remaining -= 1
            raise RoomNotFound("requested room does not exist")
        from livekit import rtc

        self._room = type("Room", (), {"connection_state": rtc.ConnectionState.CONN_CONNECTED})()

    async def _detach_track(self) -> None:
        return None

    async def shutdown(self) -> None:
        self._room = None


async def _yielding_sleep(_seconds: float) -> None:
    await asyncio.sleep(0)


async def _wait_for(predicate) -> None:
    # Registry validation now runs on a real worker thread. A fixed number of
    # zero-delay loop turns can expire before that OS thread gets CPU time.
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(.005)


def _active_room(registry):
    session, _ = registry.create_session(
        ConsentInput(policy_version="t", camera=True, live_stream=True)
    )
    return session.session_id, session.room_name


@pytest.mark.asyncio
async def test_ended_session_is_not_retried(session_registry) -> None:
    sid, room = _active_room(session_registry)
    session_registry.end_session(sid)
    StubConnection.calls = 0
    coordinator = LiveKitRtcCoordinator(
        settings=Settings(_env_file=None),
        registry=session_registry,
        consumer=object(),
        loop=asyncio.get_running_loop(),
        connection_factory=StubConnection,
        sleep=_yielding_sleep,
    )
    await coordinator.start()
    coordinator.schedule_publisher(
        room_name=room,
        publisher_identity=expected_publisher_identity(sid),
    )
    await _wait_for(lambda: room not in coordinator._targets)
    assert StubConnection.calls == 0
    await coordinator.stop()


@pytest.mark.asyncio
async def test_missing_room_stops_then_new_publisher_token_resumes(session_registry) -> None:
    sid, room = _active_room(session_registry)
    StubConnection.calls = 0
    StubConnection.failures_remaining = 2
    coordinator = LiveKitRtcCoordinator(
        settings=Settings(_env_file=None, livekit_room_not_found_max_retries=2),
        registry=session_registry,
        consumer=object(),
        loop=asyncio.get_running_loop(),
        connection_factory=StubConnection,
        sleep=_yielding_sleep,
    )
    await coordinator.start()
    identity = expected_publisher_identity(sid)
    coordinator.schedule_publisher(room_name=room, publisher_identity=identity)
    await _wait_for(lambda: StubConnection.calls == 2 and room not in coordinator._tasks)

    coordinator.schedule_publisher(room_name=room, publisher_identity=identity)
    await _wait_for(lambda: StubConnection.calls >= 3)
    assert room in coordinator._targets
    await coordinator.stop()
