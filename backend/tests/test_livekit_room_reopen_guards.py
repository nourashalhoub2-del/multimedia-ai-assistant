"""A failed, slow or racing room close must never silently re-enable an old room.

Covers the backend logic only, with fakes (no LiveKit server, no network). These
tests do NOT show that LiveKit itself enforces anything; see
docs/livekit-room-control-design.md §7 and tests/integration/ for that.

Two guards are pinned here:
  * controller tombstones: a room passed to close_room is retired permanently
    (success, failure, retry success, or pending-queue overflow all keep it
    retired), and ensure_room refuses it before any network call;
  * token route: consent and room come from one atomic snapshot, and the room
    is re-checked after ensure_room so a concurrent withdrawal or end is caught.
"""

from __future__ import annotations

import asyncio
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from tests.fixtures.livekit_errors import twirp_error as TwirpError

from app.api.deps import get_room_controller
from app.config import get_settings
from app.core.exceptions import UnauthorizedError
from app.schemas.sessions import ConsentInput
from app.services.livekit.room_control import LiveKitRoomController, RoomControlError
from app.services.sessions.registry import InMemorySessionRegistry

FULL = {"policy_version": "t", "camera": True, "microphone": False, "live_stream": True}


def _room() -> str:
    return f"assist-{uuid4()}"


class FakeRoomService:
    """Scripted outcomes (None = success); optional hooks simulate concurrency."""

    def __init__(self, outcomes: list[object] | None = None) -> None:
        self.outcomes = list(outcomes or [])
        self.deleted: list[str] = []
        self.created: list[str] = []
        self.on_create = None
        self.on_delete = None

    async def _next(self) -> None:
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome

    async def delete_room(self, room_name: str) -> None:
        self.deleted.append(room_name)
        if self.on_delete is not None:
            self.on_delete(room_name)
        await self._next()

    async def create_room(self, room_name: str, *, max_participants: int, empty_timeout: int) -> None:
        self.created.append(room_name)
        if self.on_create is not None:
            # Runs inside the controller's asyncio.run; do blocking registry work in
            # a worker thread so it looks like a concurrent request.
            await asyncio.to_thread(self.on_create, room_name)
        await self._next()

    async def aclose(self) -> None:
        return None


def _controller(service: FakeRoomService, **kwargs) -> LiveKitRoomController:
    kwargs.setdefault("timeout_seconds", 0.5)
    return LiveKitRoomController(lambda: service, **kwargs)


# ----- controller tombstones ------------------------------------------------------


def test_successfully_closed_room_is_never_recreated() -> None:
    room, service = _room(), FakeRoomService()
    controller = _controller(service)
    controller.close_room(room, reason="session_ended")
    with pytest.raises(RoomControlError) as exc:
        controller.ensure_room(room)
    assert exc.value.kind == "room_retired" and exc.value.retryable is False
    assert service.created == []


def test_room_stays_retired_after_failed_close_is_retried_successfully() -> None:
    room = _room()
    service = FakeRoomService([TwirpError("unavailable", "down")])
    controller = _controller(service)
    with pytest.raises(RoomControlError):
        controller.close_room(room, reason="consent_withdrawn")
    assert controller.retry_pending().closed == 1 and controller.pending_count == 0
    with pytest.raises(RoomControlError) as exc:
        controller.ensure_room(room)
    assert exc.value.kind == "room_retired"
    assert service.created == []


def test_room_stays_retired_after_its_pending_close_is_dropped_on_overflow() -> None:
    service = FakeRoomService([TwirpError("unavailable", "down")] * 3)
    controller = _controller(service, max_pending=1)
    first, second = _room(), _room()
    for room in (first, second):
        with pytest.raises(RoomControlError):
            controller.close_room(room, reason="session_ended")
    assert controller.dropped_pending == 1 and controller.pending_count == 1
    with pytest.raises(RoomControlError) as exc:
        controller.ensure_room(first)  # its retry entry is gone; the tombstone is not
    assert exc.value.kind == "room_retired"
    assert service.created == []


@pytest.mark.parametrize(
    "failure",
    [TwirpError("unauthenticated", "bad key"), asyncio.TimeoutError(), ValueError("not json")],
)
def test_every_close_failure_kind_retires_the_room(failure: BaseException) -> None:
    room, service = _room(), FakeRoomService([failure])
    controller = _controller(service)
    with pytest.raises(RoomControlError):
        controller.close_room(room, reason="session_ended")
    assert controller.is_retired(room)
    with pytest.raises(RoomControlError):
        controller.ensure_room(room)
    assert service.created == []


def test_room_is_retired_before_the_delete_call_is_made() -> None:
    room, service = _room(), FakeRoomService()
    controller = _controller(service)
    seen: list[bool] = []
    service.on_delete = lambda name: seen.append(controller.is_retired(name))
    controller.close_room(room, reason="consent_withdrawn")
    assert seen == [True]


def test_invalid_room_name_is_neither_retired_nor_contacted() -> None:
    service = FakeRoomService()
    controller = _controller(service)
    with pytest.raises(RoomControlError) as exc:
        controller.close_room("assist-not-a-uuid", reason="session_ended")
    assert exc.value.kind == "invalid_room" and not controller.is_retired("assist-not-a-uuid")
    assert service.deleted == []


def test_tombstones_are_bounded_and_pending_still_blocks_an_evicted_room() -> None:
    service = FakeRoomService([TwirpError("unavailable", "down")] + [None] * 3)
    controller = _controller(service, max_retired=2)
    oldest = _room()
    with pytest.raises(RoomControlError):
        controller.close_room(oldest, reason="session_ended")  # pending
    for _ in range(2):
        controller.close_room(_room(), reason="session_ended")
    assert controller.dropped_retired == 1 and not controller.is_retired(oldest)
    with pytest.raises(RoomControlError) as exc:
        controller.ensure_room(oldest)  # tombstone evicted, but its close is still pending
    assert exc.value.kind == "unavailable"
    assert service.created == []


def test_unclosed_room_can_still_be_created() -> None:
    room, service = _room(), FakeRoomService()
    _controller(service).ensure_room(room)
    assert service.created == [room]


def test_max_retired_must_be_positive() -> None:
    with pytest.raises(ValueError):
        _controller(FakeRoomService(), max_retired=0)


# ----- registry atomic snapshot ---------------------------------------------------


def test_media_snapshot_is_consistent_and_refuses_inactive_sessions(
    session_registry: InMemorySessionRegistry,
) -> None:
    session, _ = session_registry.create_session(ConsentInput(**FULL))
    snap = session_registry.media_snapshot(session.session_id)
    assert (snap.room_name, snap.room_generation) == (f"assist-{session.session_id}", 0)
    assert snap.consent.camera and snap.consent.live_stream
    session_registry.update_consent(session.session_id, ConsentInput(**{**FULL, "camera": False}))
    snap = session_registry.media_snapshot(session.session_id)
    assert snap.room_name.endswith("-g1") and snap.consent.camera is False
    session_registry.end_session(session.session_id)
    with pytest.raises(UnauthorizedError):
        session_registry.media_snapshot(session.session_id)


# ----- token route: races between issuance and withdrawal/end ---------------------


@pytest.fixture
def streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVEKIT_URL", "wss://lk.test.invalid")
    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s" * 32)
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _start(client: TestClient) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": FULL}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _token(client: TestClient, sid: str, credential: str):
    return client.post(
        "/api/v1/livekit/token",
        json={"session_id": sid, "role": "publisher"},
        headers={"Authorization": f"Bearer {credential}"},
    )


def _install(client: TestClient, service: FakeRoomService) -> LiveKitRoomController:
    controller = _controller(service)
    client.app.dependency_overrides[get_room_controller] = lambda: controller
    return controller


def test_withdrawal_during_room_creation_withholds_token_and_recloses_the_room(
    secure_client: TestClient, session_registry: InMemorySessionRegistry, streaming: None
) -> None:
    service = FakeRoomService()
    controller = _install(secure_client, service)
    sid, credential = _start(secure_client)

    def concurrent_withdrawal(room_name: str) -> None:
        service.on_create = None
        session_registry.update_consent(UUID(sid), ConsentInput(**{**FULL, "camera": False}))

    service.on_create = concurrent_withdrawal
    response = _token(secure_client, sid, credential)
    assert response.status_code == 503
    assert response.json()["error"] == "service_unavailable"
    assert "token" not in response.json()
    g0 = f"assist-{sid}"
    assert service.created == [g0] and service.deleted == [g0]  # re-closed by the route
    assert controller.is_retired(g0)
    # The client retries: consent is withdrawn now, so no token and no room at all.
    retry = _token(secure_client, sid, credential)
    assert retry.status_code == 403 and retry.json()["error"] == "consent_required"
    assert service.created == [g0]


def test_regrant_after_race_issues_only_the_new_generation(
    secure_client: TestClient, session_registry: InMemorySessionRegistry, streaming: None
) -> None:
    service = FakeRoomService()
    _install(secure_client, service)
    sid, credential = _start(secure_client)
    service.on_create = lambda _: (
        setattr(service, "on_create", None),
        session_registry.update_consent(UUID(sid), ConsentInput(**{**FULL, "live_stream": False})),
    )
    assert _token(secure_client, sid, credential).status_code == 503
    session_registry.update_consent(UUID(sid), ConsentInput(**FULL))
    response = _token(secure_client, sid, credential)
    assert response.status_code == 200 and response.json()["room_name"] == f"assist-{sid}-g1"
    assert service.created == [f"assist-{sid}", f"assist-{sid}-g1"]


def test_session_end_during_room_creation_returns_401_and_recloses_the_room(
    secure_client: TestClient, session_registry: InMemorySessionRegistry, streaming: None
) -> None:
    service = FakeRoomService()
    _install(secure_client, service)
    sid, credential = _start(secure_client)
    service.on_create = lambda _: (
        setattr(service, "on_create", None),
        session_registry.end_session(UUID(sid)),
    )
    response = _token(secure_client, sid, credential)
    assert response.status_code == 401 and response.json()["error"] == "session_ended"
    assert service.deleted == [f"assist-{sid}"]


def test_failed_reclose_after_race_is_queued_and_room_stays_retired(
    secure_client: TestClient, session_registry: InMemorySessionRegistry, streaming: None
) -> None:
    # create succeeds, the route's re-close fails: it must be queued, not forgotten.
    service = FakeRoomService([None, TwirpError("unavailable", "down")])
    controller = _install(secure_client, service)
    sid, credential = _start(secure_client)
    service.on_create = lambda _: (
        setattr(service, "on_create", None),
        session_registry.update_consent(UUID(sid), ConsentInput(**{**FULL, "camera": False})),
    )
    assert _token(secure_client, sid, credential).status_code == 503
    g0 = f"assist-{sid}"
    assert controller.pending_count == 1 and controller.is_retired(g0)
    with pytest.raises(RoomControlError):
        controller.ensure_room(g0)


def test_no_race_means_no_extra_close(
    secure_client: TestClient, streaming: None
) -> None:
    service = FakeRoomService()
    _install(secure_client, service)
    sid, credential = _start(secure_client)
    assert _token(secure_client, sid, credential).status_code == 200
    assert service.created == [f"assist-{sid}"] and service.deleted == []


def test_streaming_remains_disabled_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MEDIA_STREAMING_ENABLED", raising=False)
    get_settings.cache_clear()
    try:
        assert get_settings().media_streaming_enabled is False
    finally:
        get_settings.cache_clear()
