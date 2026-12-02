"""Natural session expiry must disconnect LiveKit participants (fakes only).

Before this fix only /end and consent withdrawal closed the room; a session that
simply expired left already-connected participants connected (no request ever
triggered a close). Not verified on a real LiveKit server.
"""

from __future__ import annotations

import logging

from tests.fixtures.livekit_errors import twirp_error as TwirpError

from app.schemas.sessions import ConsentInput
from app.services.livekit.room_control import LiveKitRoomController, RoomControlError, close_expired_rooms
from app.services.sessions.cleanup import SessionCleanupWorker
from app.services.sessions.registry import InMemorySessionRegistry
from tests.conftest import FakeClock

FULL = dict(policy_version="t", camera=True, microphone=False, live_stream=True)


class FakeRoomService:
    def __init__(self, outcomes=None) -> None:
        self.outcomes, self.deleted = list(outcomes or []), []

    async def delete_room(self, room_name: str) -> None:
        self.deleted.append(room_name)
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if outcome:
                raise outcome

    async def create_room(self, room_name, *, max_participants, empty_timeout) -> None:
        return None

    async def aclose(self) -> None:
        return None


def _setup(outcomes=None):
    clock = FakeClock()
    registry = InMemorySessionRegistry(
        session_ttl_seconds=600, viewer_grant_ttl_seconds=60, max_viewer_grants=2, clock=clock
    )
    service = FakeRoomService(outcomes)
    controller = LiveKitRoomController(lambda: service, timeout_seconds=0.5)
    closed = []
    worker = SessionCleanupWorker(
        registry, retention_seconds=3600, interval_seconds=30, batch_limit=10,
        on_expired_rooms=lambda names: closed.append(close_expired_rooms(controller, names)),
    )
    worker.closed = closed
    return clock, registry, service, controller, worker


def test_expiry_closes_the_current_generation_room_once() -> None:
    clock, registry, service, controller, worker = _setup()
    session, _ = registry.create_session(ConsentInput(**FULL))
    registry.update_consent(session.session_id, ConsentInput(**{**FULL, "camera": False}))  # -> g1
    registry.update_consent(session.session_id, ConsentInput(**FULL))
    clock.advance(601)

    worker.run_once()
    room = f"assist-{session.session_id}-g1"
    assert service.deleted == [room] and worker.closed == [1]
    try:
        controller.ensure_room(room)
        raise AssertionError("expired room must stay retired")
    except RoomControlError as exc:
        assert exc.kind == "room_retired"

    worker.run_once()
    assert service.deleted == [room]  # expiry is handled exactly once


def test_ended_and_active_sessions_are_not_closed_by_expiry() -> None:
    clock, registry, service, _, worker = _setup()
    ended, _ = registry.create_session(ConsentInput(**FULL))
    registry.end_session(ended.session_id)  # /end already closed its room
    clock.advance(300)
    active, _ = registry.create_session(ConsentInput(**FULL))
    clock.advance(301)  # first expired (but ended), second still active
    worker.run_once()
    assert service.deleted == []


def test_failed_expiry_close_is_queued_and_logged_without_room_names(caplog) -> None:
    clock, registry, service, controller, worker = _setup([TwirpError("unavailable", "down")])
    session, _ = registry.create_session(ConsentInput(**FULL))
    clock.advance(601)
    with caplog.at_level(logging.INFO):
        result = worker.run_once()
    assert result.newly_expired == 1 and worker.closed == [0]
    assert controller.pending_count == 1
    assert str(session.session_id) not in caplog.text
    assert controller.retry_pending().closed == 1


def test_worker_without_controller_is_unchanged() -> None:
    clock = FakeClock()
    registry = InMemorySessionRegistry(session_ttl_seconds=60, viewer_grant_ttl_seconds=60, max_viewer_grants=1, clock=clock)
    registry.create_session(ConsentInput(**FULL))
    clock.advance(61)
    worker = SessionCleanupWorker(registry, retention_seconds=3600, interval_seconds=30, batch_limit=10)
    assert worker.run_once().newly_expired == 1


def test_purge_result_reports_expired_rooms() -> None:
    clock = FakeClock()
    registry = InMemorySessionRegistry(session_ttl_seconds=60, viewer_grant_ttl_seconds=60, max_viewer_grants=1, clock=clock)
    session, _ = registry.create_session(ConsentInput(**FULL))
    clock.advance(61)
    result = registry.purge_expired(retention_seconds=3600)
    assert result.expired_rooms == (f"assist-{session.session_id}",)
    assert registry.purge_expired(retention_seconds=3600).expired_rooms == ()


def test_handler_failure_does_not_stop_cleanup() -> None:
    clock = FakeClock()
    registry = InMemorySessionRegistry(session_ttl_seconds=60, viewer_grant_ttl_seconds=60, max_viewer_grants=1, clock=clock)
    registry.create_session(ConsentInput(**FULL))
    clock.advance(61)

    def boom(names):
        raise RuntimeError("controller exploded")

    worker = SessionCleanupWorker(registry, retention_seconds=0, interval_seconds=30, batch_limit=10, on_expired_rooms=boom)
    result = worker.run_once()
    assert result.newly_expired == 1 and result.purged_sessions == 1
    assert worker.expired_room_handler_failures == 1


def test_app_wires_expiry_room_closing() -> None:
    from pathlib import Path

    import app.main as main

    source = Path(main.__file__).read_text(encoding="utf-8")
    assert "on_expired_rooms=lambda names: close_expired_rooms(rooms, names)" in source
