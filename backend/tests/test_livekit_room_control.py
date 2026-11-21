"""LiveKit room controller tests with fakes (no LiveKit server, no network).

These show the controller logic only. They do NOT show that room revocation works
against a real LiveKit server (D6 stays open until that is tested).
"""

from __future__ import annotations

import asyncio
import logging
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from tests.fixtures.livekit_errors import twirp_error as TwirpError

from app.api.deps import get_room_controller
from app.config import Settings, get_settings
from app.main import create_app
from app.services.livekit.room_control import (
    LiveKitRoomController,
    NoLiveKitRoomController,
    RoomClosureRetryWorker,
    RoomControlError,
    classify_failure,
    close_room_safely,
)
from app.services.livekit.room_control_factory import UNVERIFIED_MESSAGE, create_room_controller

FULL = {"policy_version": "t", "camera": True, "microphone": False, "live_stream": True}


def _room() -> str:
    return f"assist-{uuid4()}"


class FakeRoomService:
    """Records calls; each call consumes the next scripted outcome (None = success)."""

    def __init__(self, outcomes: list[object] | None = None, delay: float = 0.0) -> None:
        self.outcomes = list(outcomes or [])
        self.delay = delay
        self.deleted: list[str] = []
        self.created: list[tuple[str, int, int]] = []
        self.closed_clients = 0

    async def _next(self) -> None:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, BaseException):
                raise outcome

    async def delete_room(self, room_name: str) -> None:
        self.deleted.append(room_name)
        await self._next()

    async def create_room(self, room_name: str, *, max_participants: int, empty_timeout: int) -> None:
        self.created.append((room_name, max_participants, empty_timeout))
        await self._next()

    async def aclose(self) -> None:
        self.closed_clients += 1


def _controller(service: FakeRoomService, **kwargs) -> LiveKitRoomController:
    kwargs.setdefault("timeout_seconds", 0.5)
    return LiveKitRoomController(lambda: service, **kwargs)


# ----- success -------------------------------------------------------------------


def test_close_room_deletes_exact_room_and_closes_client() -> None:
    service = FakeRoomService()
    controller = _controller(service)
    room = _room()
    controller.close_room(room, reason="session_ended")
    assert service.deleted == [room]
    assert service.closed_clients == 1
    assert (controller.closed, controller.pending_count) == (1, 0)


def test_not_found_counts_as_closed() -> None:
    service = FakeRoomService([TwirpError("not_found", "room not found")])
    controller = _controller(service)
    controller.close_room(_room(), reason="consent_withdrawn")
    assert controller.pending_count == 0


def test_ensure_room_creates_bounded_room_and_accepts_already_exists() -> None:
    service = FakeRoomService([None, TwirpError("already_exists", "exists")])
    controller = _controller(service, max_participants=4, empty_timeout_seconds=120)
    room = _room()
    controller.ensure_room(room)
    controller.ensure_room(room)
    assert service.created == [(room, 4, 120), (room, 4, 120)]


def test_not_found_is_not_success_for_create() -> None:
    controller = _controller(FakeRoomService([TwirpError("not_found", "x")]))
    with pytest.raises(RoomControlError) as exc:
        controller.ensure_room(_room())
    assert exc.value.kind == "unavailable"


# ----- timeout -------------------------------------------------------------------


def test_timeout_is_bounded_queued_and_client_still_closed() -> None:
    service = FakeRoomService(delay=5.0)
    controller = _controller(service, timeout_seconds=0.1)
    room = _room()
    started = time.monotonic()
    with pytest.raises(RoomControlError) as exc:
        controller.close_room(room, reason="session_ended")
    assert time.monotonic() - started < 2.0
    assert (exc.value.kind, exc.value.retryable) == ("timeout", True)
    assert controller.pending_count == 1
    assert service.closed_clients == 1


# ----- failure -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        (TwirpError("unavailable", "down"), "unavailable"),
        (TwirpError("internal", "boom"), "unavailable"),
        (TwirpError("resource_exhausted", "limit"), "unavailable"),
        (ConnectionRefusedError("refused"), "unavailable"),
        (OSError("network unreachable"), "unavailable"),
        (ValueError("not json"), "bad_response"),
        (KeyError("code"), "bad_response"),
    ],
)
def test_server_and_network_failures_are_retryable_and_queued(error: BaseException, kind: str) -> None:
    controller = _controller(FakeRoomService([error]))
    with pytest.raises(RoomControlError) as exc:
        controller.close_room(_room(), reason="session_ended")
    assert (exc.value.kind, exc.value.retryable) == (kind, True)
    assert controller.pending_count == 1


def test_client_factory_failure_is_classified() -> None:
    def broken_factory():
        raise ConnectionError("cannot build client")

    controller = LiveKitRoomController(broken_factory, timeout_seconds=0.5)
    with pytest.raises(RoomControlError):
        controller.close_room(_room(), reason="session_ended")
    assert controller.pending_count == 1


def test_retry_pending_closes_after_recovery_and_counts_attempts() -> None:
    room = _room()
    service = FakeRoomService([TwirpError("unavailable", "down"), TwirpError("unavailable", "down"), None])
    controller = _controller(service)
    with pytest.raises(RoomControlError):
        controller.close_room(room, reason="session_ended")
    first = controller.retry_pending()
    assert (first.attempted, first.closed, first.still_pending) == (1, 0, 1)
    assert controller._pending[room].attempts == 2  # noqa: SLF001
    second = controller.retry_pending()
    assert (second.closed, second.still_pending) == (1, 0)
    assert service.deleted == [room, room, room]


def test_successful_close_clears_an_older_pending_entry() -> None:
    room = _room()
    controller = _controller(FakeRoomService([TwirpError("unavailable", "x"), None]))
    with pytest.raises(RoomControlError):
        controller.close_room(room, reason="consent_withdrawn")
    controller.close_room(room, reason="session_ended")
    assert controller.pending_count == 0


def test_pending_queue_is_bounded() -> None:
    controller = _controller(FakeRoomService([TwirpError("unavailable", "x")] * 15), max_pending=10)
    for _ in range(15):
        with pytest.raises(RoomControlError):
            controller.close_room(_room(), reason="session_ended")
    assert (controller.pending_count, controller.dropped_pending) == (10, 5)
    assert controller.pending_failure_kinds() == {"unavailable": 10}


def test_room_with_pending_close_is_never_reopened() -> None:
    room = _room()
    service = FakeRoomService([TwirpError("unavailable", "x")])
    controller = _controller(service)
    with pytest.raises(RoomControlError):
        controller.close_room(room, reason="consent_withdrawn")
    with pytest.raises(RoomControlError):
        controller.ensure_room(room)
    assert service.created == []


# ----- invalid credentials ------------------------------------------------------


@pytest.mark.parametrize("code", ["unauthenticated", "permission_denied"])
def test_rejected_credentials_are_not_retryable_but_still_queued(
    code: str, caplog: pytest.LogCaptureFixture
) -> None:
    room = _room()
    controller = _controller(FakeRoomService([TwirpError(code, f"invalid token for {room}")]))
    with caplog.at_level(logging.ERROR, logger="app.services.livekit.room_control"):
        assert not close_room_safely(controller, room, reason="session_ended")
    assert controller.pending_count == 1
    assert controller.pending_failure_kinds() == {"unauthenticated": 1}
    assert "kind=unauthenticated" in caplog.text
    assert room not in caplog.text and "invalid token" not in caplog.text
    assert classify_failure(TwirpError(code, "x")) == ("unauthenticated", False)


def test_livekit_room_control_requires_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "LIVEKIT_URL"):
        monkeypatch.setenv(key, "")
    monkeypatch.setenv("LIVEKIT_ROOM_CONTROL", "livekit")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="requires LIVEKIT_URL"):
            create_app()
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("env", ["production", "staging"])
def test_unverified_controller_refused_outside_development(env: str) -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV=env,
        LIVEKIT_ROOM_CONTROL="livekit",
        LIVEKIT_URL="wss://lk.test.invalid",
        LIVEKIT_API_KEY="k",
        LIVEKIT_API_SECRET="s" * 32,
    )
    with pytest.raises(RuntimeError) as exc:
        create_room_controller(settings)
    assert str(exc.value) == UNVERIFIED_MESSAGE


# ----- session isolation -------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "",
        "assist-",
        "room-7c9e6679-7425-40de-944b-e07fc1f90ae7",
        "assist-7c9e6679-7425-10de-944b-e07fc1f90ae7",  # UUID v1
        "assist-7C9E6679-7425-40DE-944B-E07FC1F90AE7",  # not canonical lowercase
        "assist-7c9e6679-7425-40de-944b-e07fc1f90ae7-extra",
        "assist-7c9e6679-7425-40de-944b-e07fc1f90ae7\n",
        "assist-*",
    ],
)
def test_only_server_derived_room_names_are_accepted(name: str) -> None:
    calls = []
    controller = LiveKitRoomController(lambda: calls.append(1) or FakeRoomService(), timeout_seconds=0.5)
    for operation in (
        lambda: controller.close_room(name, reason="session_ended"),
        lambda: controller.ensure_room(name),
    ):
        with pytest.raises(RoomControlError) as exc:
            operation()
        assert (exc.value.kind, exc.value.retryable) == ("invalid_room", False)
    assert calls == [] and controller.pending_count == 0


@pytest.fixture
def real_controller(secure_client: TestClient) -> tuple[LiveKitRoomController, FakeRoomService]:
    service = FakeRoomService()
    controller = _controller(service, max_participants=4)
    secure_client.app.dependency_overrides[get_room_controller] = lambda: controller
    return controller, service


def _start(client: TestClient) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": FULL}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_ending_one_session_closes_only_its_room(secure_client: TestClient, real_controller) -> None:
    _, service = real_controller
    a, a_token = _start(secure_client)
    b, b_token = _start(secure_client)
    assert secure_client.post(f"/api/v1/sessions/{a}/end", headers=_bearer(a_token)).status_code == 200
    assert service.deleted == [f"assist-{a}"]
    assert secure_client.put(
        f"/api/v1/sessions/{b}/consent", json={**FULL, "camera": False}, headers=_bearer(b_token)
    ).status_code == 200
    assert service.deleted == [f"assist-{a}", f"assist-{b}"]


def test_other_sessions_and_viewers_cannot_close_a_room(secure_client: TestClient, real_controller) -> None:
    _, service = real_controller
    a, a_token = _start(secure_client)
    _, b_token = _start(secure_client)
    viewer = secure_client.post(f"/api/v1/sessions/{a}/viewer-grants", headers=_bearer(a_token)).json()[
        "credential"
    ]["access_token"]
    for token in (b_token, viewer):
        assert secure_client.post(f"/api/v1/sessions/{a}/end", headers=_bearer(token)).status_code == 403
        assert secure_client.put(
            f"/api/v1/sessions/{a}/consent", json={**FULL, "camera": False}, headers=_bearer(token)
        ).status_code == 403
    assert service.deleted == []


def test_controller_failure_over_http_keeps_end_successful_and_queues(
    secure_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    service = FakeRoomService([TwirpError("unavailable", "down")])
    controller = _controller(service)
    secure_client.app.dependency_overrides[get_room_controller] = lambda: controller
    sid, token = _start(secure_client)
    with caplog.at_level(logging.ERROR, logger="app.services.livekit.room_control"):
        response = secure_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(token))
    assert response.status_code == 200 and response.json()["status"] == "ended"
    assert controller.pending_count == 1
    assert sid not in caplog.text


# ----- event loop guard -----------------------------------------------------------


def test_close_room_from_running_event_loop_fails_fast_without_blocking() -> None:
    service = FakeRoomService()
    controller = _controller(service)

    async def inside_loop() -> RoomControlError:
        with pytest.raises(RoomControlError) as exc:
            controller.close_room(_room(), reason="session_ended")
        return exc.value

    error = asyncio.run(inside_loop())
    assert error.kind == "event_loop"
    assert service.deleted == [] and controller.pending_count == 1


# ----- retry worker and lifespan --------------------------------------------------


class _TickedSleep:
    """Fake ``sleep`` for RoomClosureRetryWorker: lets ``ticks`` loop runs through, then parks.

    When the worker calls sleep for tick ``ticks + 1``, every earlier run of the
    loop (including its exception handling) has fully finished, so the test
    can stop the worker and assert exact counts with no real-time waiting.
    """

    def __init__(self, ticks: int) -> None:
        self.ticks = ticks
        self.calls = 0
        self.intervals: list[float] = []
        self.parked = asyncio.Event()

    async def __call__(self, interval: float) -> None:
        self.calls += 1
        self.intervals.append(interval)
        if self.calls > self.ticks:
            self.parked.set()
            await asyncio.Event().wait()  # until the worker is cancelled


async def _run_ticks(worker: RoomClosureRetryWorker, sleep: _TickedSleep) -> None:
    worker.start()
    # Safety net only; the event is set after a fixed number of loop runs.
    await asyncio.wait_for(sleep.parked.wait(), timeout=10)
    await worker.stop()


def test_retry_worker_drains_queue_and_stops() -> None:
    service = FakeRoomService([TwirpError("unavailable", "x")])
    controller = _controller(service)
    with pytest.raises(RoomControlError):
        controller.close_room(_room(), reason="session_ended")
    assert controller.pending_count == 1

    async def scenario() -> None:
        sleep = _TickedSleep(ticks=1)
        worker = RoomClosureRetryWorker(controller, interval_seconds=7.5, sleep=sleep)
        await _run_ticks(worker, sleep)
        assert not worker.running
        assert sleep.intervals == [7.5, 7.5]
        assert worker.failures == 0

    asyncio.run(scenario())
    assert controller.pending_count == 0


def test_retry_worker_survives_errors() -> None:
    class Exploding:
        calls = 0

        def retry_pending(self):
            Exploding.calls += 1
            raise RuntimeError("boom")

    async def scenario() -> RoomClosureRetryWorker:
        sleep = _TickedSleep(ticks=3)
        worker = RoomClosureRetryWorker(Exploding(), interval_seconds=60, sleep=sleep)  # type: ignore[arg-type]
        await _run_ticks(worker, sleep)
        return worker

    worker = asyncio.run(scenario())
    # Every failing run was counted and the loop kept going after each one.
    assert Exploding.calls == 3
    assert worker.failures == 3
    assert not worker.running


def test_lifespan_with_livekit_controller_starts_retry_worker_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.services.livekit.room_control as module

    constructed = []
    monkeypatch.setattr(module.LiveKitApiRoomService, "__init__", lambda self, *a, **k: constructed.append(1))
    monkeypatch.setenv("LIVEKIT_ROOM_CONTROL", "livekit")
    monkeypatch.setenv("LIVEKIT_URL", "wss://lk.test.invalid")
    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s" * 32)
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app):
        assert isinstance(get_room_controller(), LiveKitRoomController)
        worker = app.state.room_closure_retry
        assert worker.running
    get_settings.cache_clear()
    assert not worker.running
    assert constructed == []  # no client (and no network) at startup


def test_default_is_noop_controller_and_streaming_disabled() -> None:
    settings = Settings(_env_file=None)
    assert settings.livekit_room_control == "none"
    assert settings.media_streaming_enabled is False
    controller = create_room_controller(settings)
    assert isinstance(controller, NoLiveKitRoomController) and controller.configured is False


# ----- token route: ensure_room only after every gate -----------------------------


@pytest.fixture
def streaming_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVEKIT_URL", "wss://lk.test.invalid")
    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s" * 32)
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()


def test_token_issuance_creates_the_room_first(
    secure_client: TestClient, real_controller, streaming_env: None
) -> None:
    _, service = real_controller
    sid, token = _start(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_bearer(token)
    )
    assert response.status_code == 200
    assert service.created == [(f"assist-{sid}", 4, 300)]


def test_room_creation_failure_returns_503_without_token(
    secure_client: TestClient, streaming_env: None
) -> None:
    service = FakeRoomService([TwirpError("unavailable", "down")])
    secure_client.app.dependency_overrides[get_room_controller] = lambda: _controller(service)
    sid, token = _start(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_bearer(token)
    )
    assert response.status_code == 503
    assert response.json()["error"] == "service_unavailable"
    assert "token" not in response.json()


def test_no_room_created_when_streaming_disabled_or_consent_missing(
    secure_client: TestClient, real_controller, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, service = real_controller
    monkeypatch.setenv("LIVEKIT_URL", "wss://lk.test.invalid")
    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s" * 32)
    monkeypatch.delenv("MEDIA_STREAMING_ENABLED", raising=False)
    get_settings.cache_clear()
    sid, token = _start(secure_client)
    disabled = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_bearer(token)
    )
    assert disabled.status_code == 503 and disabled.json()["error"] == "streaming_disabled"

    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    secure_client.put(f"/api/v1/sessions/{sid}/consent", json={**FULL, "live_stream": False}, headers=_bearer(token))
    no_consent = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_bearer(token)
    )
    assert no_consent.status_code == 403 and no_consent.json()["error"] == "consent_required"
    assert service.created == []


def test_pending_close_of_old_generation_never_reopens_it(
    secure_client: TestClient, streaming_env: None
) -> None:
    """Withdrawal retires generation 0; its close fails and stays queued. The
    re-grant issues a token for generation 1 only, and generation 0 is never
    recreated. (Superseded single-room behaviour: re-grant used to be refused.)"""
    service = FakeRoomService([TwirpError("unavailable", "down")])
    controller = _controller(service)
    secure_client.app.dependency_overrides[get_room_controller] = lambda: controller
    sid, token = _start(secure_client)
    secure_client.put(f"/api/v1/sessions/{sid}/consent", json={**FULL, "camera": False}, headers=_bearer(token))
    assert service.deleted == [f"assist-{sid}"] and controller.pending_count == 1
    secure_client.put(f"/api/v1/sessions/{sid}/consent", json=FULL, headers=_bearer(token))
    response = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_bearer(token)
    )
    assert response.status_code == 200
    assert response.json()["room_name"] == f"assist-{sid}-g1"
    assert [c[0] for c in service.created] == [f"assist-{sid}-g1"]
    assert controller.pending_count == 1  # old room close still queued for retry
    with pytest.raises(RoomControlError):
        controller.ensure_room(f"assist-{sid}")  # the retired room can never be reopened
