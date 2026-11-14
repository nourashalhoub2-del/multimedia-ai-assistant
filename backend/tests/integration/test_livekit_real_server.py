"""Real self-hosted LiveKit server checks (synthetic participants only).

SKIPPED BY DEFAULT. Nothing here has been run yet: it needs an approved,
self-hosted LiveKit server (docs/livekit-real-server-test-plan.md). Until these
pass, room revocation and old-token rejection must not be described as working.

Enable:
    LIVEKIT_INTEGRATION=1
    LIVEKIT_URL=ws://127.0.0.1:7880        # loopback/LAN only (see _require_self_hosted)
    LIVEKIT_API_KEY=... LIVEKIT_API_SECRET=...   # from an untracked .env, never committed
Optional:
    LIVEKIT_VALIDATE_PATH=/rtc/validate    # signalling pre-check endpoint
    LIVEKIT_JOIN_CMD="<cmd with {url} and {token}>"   # Tier B: a real (synthetic) join
    LIVEKIT_INTEGRATION_SKEW=1             # slow (~2 min) clock-skew measurement

Rules: no camera, microphone, recordings or user media. Tier B asserts the joined
participant publishes NO tracks. Tokens and room names are never printed.

Tier A uses only installed packages (livekit-api, aiohttp). Tier B needs an
external join client (e.g. the LiveKit CLI); installing one needs approval.

Task 28 (operator grants): JWT claims verified in ``tests/test_livekit_operator_grants.py``
(TokenVerifier). Real-room ``publishData``/RPC without A/V publish is **NOT VERIFIED** here.

Task 27 (frame sampler): video-track subscription requires the ``livekit`` RTC
Python package, which is **not** in backend requirements (only ``livekit-api``).
Until that dependency is approved and a subscribe/join harness exists here, real
stream sampling is **NOT VERIFIED** — CI uses ``tests/test_livekit_frame_sampler.py``.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import shlex
import subprocess
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from datetime import timedelta
from urllib.parse import urlparse
from uuid import uuid4

import pytest

pytestmark = [
    pytest.mark.skipif(
        os.getenv("LIVEKIT_INTEGRATION") != "1",
        reason="real LiveKit server tests are opt-in (LIVEKIT_INTEGRATION=1); infrastructure not approved yet",
    ),
]

FULL = {"policy_version": "it", "camera": True, "microphone": False, "live_stream": True}
WAIT_SECONDS = 10.0


# ----- environment -----------------------------------------------------------------


def _env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        pytest.skip(f"{name} is not set")
    return value


def _require_self_hosted(url: str) -> None:
    """Refuse anything that is not loopback/LAN: these tests must never hit a cloud service."""
    host = urlparse(url).hostname or ""
    if host == "localhost":
        return
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pytest.fail("LIVEKIT_URL must be a loopback or private IP address for integration tests")
    if not (address.is_loopback or address.is_private):
        pytest.fail("LIVEKIT_URL must be a loopback or private IP address for integration tests")


@pytest.fixture(scope="module")
def server() -> dict[str, str]:
    url, key, secret = _env("LIVEKIT_URL"), _env("LIVEKIT_API_KEY"), _env("LIVEKIT_API_SECRET")
    _require_self_hosted(url)
    http = url.replace("wss://", "https://", 1).replace("ws://", "http://", 1).rstrip("/")
    return {"url": url, "http": http, "key": key, "secret": secret}


def _api(server: dict[str, str], fn: Callable, *, secret: str | None = None):
    import aiohttp
    from livekit import api

    async def run():
        client = api.LiveKitAPI(
            server["url"], server["key"], secret or server["secret"],
            timeout=aiohttp.ClientTimeout(total=WAIT_SECONDS),
        )
        try:
            return await fn(client, api)
        finally:
            await client.aclose()

    return asyncio.run(run())


def _rooms(server: dict[str, str]) -> dict[str, object]:
    async def fn(client, api):
        return (await client.room.list_rooms(api.ListRoomsRequest())).rooms

    return {room.name: room for room in _api(server, fn)}


def _participants(server: dict[str, str], room: str) -> list[object]:
    async def fn(client, api):
        try:
            return list((await client.room.list_participants(api.ListParticipantsRequest(room=room))).participants)
        except api.TwirpError as exc:
            if exc.code.lower() == "not_found":
                return []
            raise

    return _api(server, fn)


def _validate(server: dict[str, str], token: str) -> int:
    """HTTP status of the signalling pre-check for ``token`` (200 = would be admitted)."""
    import aiohttp

    path = os.getenv("LIVEKIT_VALIDATE_PATH", "/rtc/validate")

    async def run() -> int:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=WAIT_SECONDS)) as s:
            async with s.get(server["http"] + path, params={"access_token": token}) as response:
                return response.status

    return asyncio.run(run())


def _mint(server: dict[str, str], room: str, *, ttl_seconds: int = 60) -> str:
    """A synthetic token minted directly (not via the backend), for server-behaviour checks."""
    from livekit import api

    return (
        api.AccessToken(server["key"], server["secret"])
        .with_identity(f"it-synthetic-{uuid4().hex[:8]}")
        .with_ttl(timedelta(seconds=ttl_seconds))
        .with_grants(api.VideoGrants(room_join=True, room=room, can_publish=False))
        .to_jwt()
    )


def _wait(predicate: Callable[[], bool], timeout: float = WAIT_SECONDS) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.25)
    return predicate()


# ----- backend app wired to the real controller ------------------------------------


@pytest.fixture
def app_client(server: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> Generator:
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    # Process-local opt-in for THIS test run only; the shipped default stays false.
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    monkeypatch.setenv("LIVEKIT_ROOM_CONTROL", "livekit")
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        yield client
    get_settings.cache_clear()


def _bearer(credential: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {credential}"}


def _start(client) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": FULL}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _viewer(client, sid: str, owner: str) -> str:
    body = client.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=_bearer(owner)).json()
    return body["credential"]["access_token"]


def _lk(client, sid: str, credential: str, role: str = "publisher") -> dict:
    response = client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": role}, headers=_bearer(credential)
    )
    assert response.status_code == 200, response.json().get("error")
    return response.json()


def _consent(client, sid: str, owner: str, **changes: bool) -> dict:
    response = client.put(f"/api/v1/sessions/{sid}/consent", json={**FULL, **changes}, headers=_bearer(owner))
    assert response.status_code == 200
    return response.json()


# ----- Tier A: RoomService + signalling pre-check (installed packages only) --------


def test_a1_server_reachable_with_configured_credentials(server) -> None:
    _rooms(server)  # raises on network or credential failure


def test_a2_wrong_secret_is_classified_unauthenticated_and_queued(server) -> None:
    from app.services.livekit.room_control import (
        LiveKitApiRoomService,
        LiveKitRoomController,
        RoomControlError,
    )

    controller = LiveKitRoomController(
        lambda: LiveKitApiRoomService(server["url"], server["key"], "x" * 40, timeout_seconds=5),
        timeout_seconds=5,
    )
    with pytest.raises(RoomControlError) as exc:
        controller.close_room(f"assist-{uuid4()}", reason="session_ended")
    assert exc.value.kind == "unauthenticated" and controller.pending_count == 1


def test_a3_delete_missing_room_counts_as_success_and_create_is_idempotent(server) -> None:
    from app.services.livekit.room_control import LiveKitApiRoomService, LiveKitRoomController

    controller = LiveKitRoomController(
        lambda: LiveKitApiRoomService(server["url"], server["key"], server["secret"], timeout_seconds=5),
        timeout_seconds=5,
    )
    room = f"assist-{uuid4()}"
    controller.close_room(f"assist-{uuid4()}", reason="session_ended")  # NOT_FOUND -> success
    controller.ensure_room(room)
    controller.ensure_room(room)  # ALREADY_EXISTS (or idempotent create) -> success
    assert room in _rooms(server)
    controller.close_room(room, reason="session_ended")
    assert _wait(lambda: room not in _rooms(server))


def test_a4_auto_create_is_off(server) -> None:
    """C1: a valid token for a room that does not exist must be refused."""
    room = f"assist-{uuid4()}"
    status = _validate(server, _mint(server, room))
    assert status != 200, "server admitted a token for a non-existent room: set room.auto_create: false"
    assert room not in _rooms(server)


def test_a5_backend_end_closes_room_and_old_token_is_refused(server, app_client) -> None:
    from app.config import get_settings

    sid, owner = _start(app_client)
    token = _lk(app_client, sid, owner)
    room = token["room_name"]
    created = _rooms(server).get(room)
    assert created is not None
    assert created.max_participants == 1 + get_settings().max_viewer_grants_per_session
    assert _validate(server, token["token"]) == 200
    assert app_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(owner)).status_code == 200
    assert _wait(lambda: room not in _rooms(server))
    assert _validate(server, token["token"]) != 200


def test_a6_withdrawal_moves_generation_and_old_tokens_are_refused(server, app_client) -> None:
    sid, owner = _start(app_client)
    viewer = _viewer(app_client, sid, owner)
    g0_owner, g0_viewer = _lk(app_client, sid, owner), _lk(app_client, sid, viewer, "viewer")
    g0 = g0_owner["room_name"]
    _consent(app_client, sid, owner, camera=False)
    assert _wait(lambda: g0 not in _rooms(server))
    _consent(app_client, sid, owner)
    g1_owner = _lk(app_client, sid, owner)
    assert g1_owner["room_name"] == f"{g0}-g1" and g1_owner["room_name"] in _rooms(server)
    assert g0 not in _rooms(server)
    for old in (g0_owner, g0_viewer):  # bound to the retired room, which may not be re-created
        assert _validate(server, old["token"]) != 200
    assert g0 not in _rooms(server)
    app_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(owner))


def test_a7_closing_one_session_never_affects_another(server, app_client) -> None:
    a, a_owner = _start(app_client)
    b, b_owner = _start(app_client)
    room_a, room_b = _lk(app_client, a, a_owner)["room_name"], _lk(app_client, b, b_owner)["room_name"]
    app_client.post(f"/api/v1/sessions/{a}/end", headers=_bearer(a_owner))
    assert _wait(lambda: room_a not in _rooms(server))
    assert room_b in _rooms(server)
    app_client.post(f"/api/v1/sessions/{b}/end", headers=_bearer(b_owner))


def test_a8_failed_close_is_retried_and_room_is_never_reopened(server) -> None:
    """Outage simulated by an unreachable local port, then the real server is used."""
    from app.services.livekit.room_control import (
        LiveKitApiRoomService,
        LiveKitRoomController,
        RoomControlError,
    )

    target = {"url": "ws://127.0.0.1:9"}  # discard port: connection refused
    controller = LiveKitRoomController(
        lambda: LiveKitApiRoomService(target["url"], server["key"], server["secret"], timeout_seconds=3),
        timeout_seconds=3,
    )
    room = f"assist-{uuid4()}"
    target["url"] = server["url"]
    controller.ensure_room(room)
    target["url"] = "ws://127.0.0.1:9"
    with pytest.raises(RoomControlError):
        controller.close_room(room, reason="consent_withdrawn")
    assert controller.pending_count == 1 and room in _rooms(server)
    target["url"] = server["url"]
    assert controller.retry_pending().closed == 1
    assert _wait(lambda: room not in _rooms(server))
    with pytest.raises(RoomControlError):
        controller.ensure_room(room)
    assert room not in _rooms(server)


@pytest.mark.skipif(os.getenv("LIVEKIT_INTEGRATION_SKEW") != "1", reason="slow; opt-in")
def test_a9_measure_expired_token_leeway(server, record_property) -> None:
    """Informs D20: how long after exp does the server still admit a token?"""
    from app.services.livekit.room_control import LiveKitApiRoomService, LiveKitRoomController

    controller = LiveKitRoomController(
        lambda: LiveKitApiRoomService(server["url"], server["key"], server["secret"], timeout_seconds=5),
        timeout_seconds=5,
    )
    room = f"assist-{uuid4()}"
    controller.ensure_room(room)
    token = _mint(server, room, ttl_seconds=1)
    start, last_admitted = time.monotonic(), None
    for delay in (5, 15, 30, 45, 60, 75, 90, 120):
        time.sleep(max(0.0, start + delay - time.monotonic()))
        if _validate(server, token) == 200:
            last_admitted = delay
    record_property("last_admitted_seconds_after_issue", last_admitted)
    controller.close_room(room, reason="session_ended")
    assert last_admitted is None or last_admitted < 120


# ----- Tier B: a real synthetic participant (needs an approved join client) --------


@contextmanager
def _joined(token: dict) -> Iterator[subprocess.Popen]:
    template = os.getenv("LIVEKIT_JOIN_CMD", "").strip()
    if not template:
        pytest.skip("LIVEKIT_JOIN_CMD is not set (Tier B needs an approved join client)")
    argv = shlex.split(template.format(url=token["livekit_url"], token=token["token"]), posix=os.name != "nt")
    process = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=WAIT_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()


def _connected(server, room: str) -> list[object]:
    participants = _participants(server, room)
    for participant in participants:
        assert list(participant.tracks) == [], "synthetic participants must not publish media"
    return participants


def test_b1_end_disconnects_a_connected_participant(server, app_client) -> None:
    sid, owner = _start(app_client)
    token = _lk(app_client, sid, owner)
    with _joined(token):
        assert _wait(lambda: len(_connected(server, token["room_name"])) == 1)
        app_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(owner))
        assert _wait(lambda: token["room_name"] not in _rooms(server))
        assert _connected(server, token["room_name"]) == []


def test_b2_withdrawal_disconnects_viewer_and_old_viewer_cannot_reach_new_room(server, app_client) -> None:
    sid, owner = _start(app_client)
    viewer = _viewer(app_client, sid, owner)
    g0_viewer = _lk(app_client, sid, viewer, "viewer")
    with _joined(g0_viewer):
        assert _wait(lambda: len(_connected(server, g0_viewer["room_name"])) == 1)
        _consent(app_client, sid, owner, live_stream=False)
        assert _wait(lambda: g0_viewer["room_name"] not in _rooms(server))
    _consent(app_client, sid, owner)
    g1 = _lk(app_client, sid, owner)["room_name"]
    with _joined(g0_viewer):  # old token, re-tried after re-grant
        time.sleep(3)  # the client's exit code is client-specific; server state is the evidence
        assert _connected(server, g1) == []
        assert g0_viewer["room_name"] not in _rooms(server)
    app_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(owner))
