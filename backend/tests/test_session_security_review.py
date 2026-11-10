"""Security review findings (2026-11-09): fixes and documented current behaviour.

1. Stored-session memory bound (fix): create -> end loops previously grew memory,
   because ended sessions do not count toward MAX_ACTIVE_SESSIONS.
2. LiveKit room-control seam (D6 preparation): end/consent withdrawal call a
   RoomController; the default performs no network call.
3. Restart behaviour (documented limitation): in-memory sessions do not survive.
4. Consent withdrawal scope (documented current policy, decision D17).
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.deps import get_room_controller, get_session_rate_limiter
from app.config import Settings, get_settings
from app.core.exceptions import ServiceUnavailableError, UnauthorizedError
from app.main import create_app
from app.schemas.sessions import ConsentInput, ConsentRecord
from app.services.livekit.room_control import (
    NoLiveKitRoomController,
    close_room_safely,
    media_consent_withdrawn,
)
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import InMemorySessionRegistry
from tests.conftest import FakeClock

CONSENT = ConsentInput(policy_version="t", camera=True, microphone=True, live_stream=True)
FULL = {"policy_version": "t", "camera": True, "microphone": True, "live_stream": True}


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _registry(clock: FakeClock, *, stored: int | None, active: int | None = None):
    return InMemorySessionRegistry(
        session_ttl_seconds=600,
        viewer_grant_ttl_seconds=60,
        max_viewer_grants=2,
        max_active_sessions=active,
        max_stored_sessions=stored,
        clock=clock,
    )


# ----- 1. stored-session memory bound -------------------------------------------


def test_create_end_loop_memory_is_bounded(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock, stored=5, active=3)
    for _ in range(100):
        session, _ = registry.create_session(CONSENT)
        registry.end_session(session.session_id)
        assert registry.stored_session_count() <= 5
    assert registry.stored_session_count() == 5


def test_capacity_eviction_never_removes_active_sessions(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock, stored=4, active=4)
    active = [registry.create_session(CONSENT) for _ in range(2)]
    for _ in range(10):
        session, _ = registry.create_session(CONSENT)
        registry.end_session(session.session_id)
    for session, credential in active:
        assert registry.authenticate(credential.access_token).session_id == session.session_id


def test_capacity_eviction_is_oldest_first_audited_and_revokes(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock, stored=2)
    first, first_cred = registry.create_session(CONSENT)
    registry.end_session(first.session_id)
    fake_clock.advance(10)
    second, _ = registry.create_session(CONSENT)
    registry.end_session(second.session_id)
    registry.create_session(CONSENT)  # forces eviction of the oldest inactive

    with pytest.raises(UnauthorizedError):
        registry.authenticate(first_cred.access_token)
    with pytest.raises(UnauthorizedError):
        registry.get_session(first.session_id)
    assert registry.get_session(second.session_id).status == "ended"
    purge = [e for e in registry.audit_events(first.session_id) if e.action == "session_purged"]
    assert purge and purge[0].details == {"credentials_deleted": 1, "capacity_eviction": 1}


def test_full_of_active_sessions_returns_capacity_error(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock, stored=2)
    registry.create_session(CONSENT)
    registry.create_session(CONSENT)
    with pytest.raises(ServiceUnavailableError) as exc:
        registry.create_session(CONSENT)
    assert exc.value.error == "session_capacity_reached"


def test_expired_sessions_are_also_evictable(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock, stored=2)
    registry.create_session(CONSENT)
    registry.create_session(CONSENT)
    fake_clock.advance(600)
    registry.create_session(CONSENT)
    assert registry.stored_session_count() == 2


def test_stored_bound_must_cover_active_cap(fake_clock: FakeClock) -> None:
    with pytest.raises(ValueError):
        _registry(fake_clock, stored=2, active=3)
    with pytest.raises(ValueError):
        _registry(fake_clock, stored=0)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, MAX_ACTIVE_SESSIONS="100", MAX_STORED_SESSIONS="99")
    assert Settings(_env_file=None).max_stored_sessions == 5000


def test_flutter_style_loop_over_http_stays_bounded(
    secure_client: TestClient, fake_clock: FakeClock
) -> None:
    registry = _registry(fake_clock, stored=3)
    from app.api.deps import get_session_registry

    secure_client.app.dependency_overrides[get_session_registry] = lambda: registry
    secure_client.app.dependency_overrides[get_session_rate_limiter] = lambda: SlidingWindowRateLimiter(
        max_requests=1000, window_seconds=60, clock=fake_clock
    )
    for _ in range(20):
        body = secure_client.post("/api/v1/sessions", json={"consent": FULL}).json()
        sid, token = body["session"]["session_id"], body["credential"]["access_token"]
        assert secure_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(token)).status_code == 200
    assert registry.stored_session_count() == 3


# ----- 2. LiveKit room-control seam ------------------------------------------------


class RecordingRooms:
    configured = True

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def close_room(self, room_name: str, *, reason: str) -> None:
        self.calls.append((room_name, reason))

    def ensure_room(self, room_name: str) -> None:
        return None


class FailingRooms:
    configured = True

    def ensure_room(self, room_name: str) -> None:
        return None

    def close_room(self, room_name: str, *, reason: str) -> None:
        raise ConnectionError("livekit unreachable")


@pytest.fixture
def rooms(secure_client: TestClient) -> RecordingRooms:
    recorder = RecordingRooms()
    secure_client.app.dependency_overrides[get_room_controller] = lambda: recorder
    return recorder


def _start(client: TestClient, consent: dict[str, object] = FULL) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": consent}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def test_end_session_closes_the_session_room(secure_client: TestClient, rooms: RecordingRooms) -> None:
    sid, token = _start(secure_client)
    assert secure_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(token)).status_code == 200
    assert rooms.calls == [(f"assist-{sid}", "session_ended")]


@pytest.mark.parametrize("field", ["camera", "microphone", "live_stream"])
def test_withdrawing_any_media_consent_closes_the_room(
    secure_client: TestClient, rooms: RecordingRooms, field: str
) -> None:
    sid, token = _start(secure_client)
    response = secure_client.put(
        f"/api/v1/sessions/{sid}/consent", json={**FULL, field: False}, headers=_bearer(token)
    )
    assert response.status_code == 200
    assert rooms.calls == [(f"assist-{sid}", "consent_withdrawn")]


@pytest.mark.parametrize(
    "new",
    [FULL, {**FULL, "policy_version": "t2"}],
)
def test_unchanged_or_granted_consent_does_not_close_the_room(
    secure_client: TestClient, rooms: RecordingRooms, new: dict[str, object]
) -> None:
    sid, token = _start(secure_client, {"policy_version": "t", "camera": True})
    secure_client.put(f"/api/v1/sessions/{sid}/consent", json=new, headers=_bearer(token))
    assert rooms.calls == []


def test_viewer_and_cross_session_callers_cannot_trigger_room_close(
    secure_client: TestClient, rooms: RecordingRooms
) -> None:
    sid, owner = _start(secure_client)
    viewer = secure_client.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=_bearer(owner)).json()
    _, other_owner = _start(secure_client)
    for token in (viewer["credential"]["access_token"], other_owner):
        assert secure_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(token)).status_code == 403
    assert rooms.calls == []


def test_room_controller_failure_does_not_undo_end_or_withdrawal(
    secure_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    secure_client.app.dependency_overrides[get_room_controller] = lambda: FailingRooms()
    sid, token = _start(secure_client)
    with caplog.at_level(logging.ERROR, logger="app.services.livekit.room_control"):
        withdraw = secure_client.put(
            f"/api/v1/sessions/{sid}/consent", json={**FULL, "live_stream": False}, headers=_bearer(token)
        )
        end = secure_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(token))
    assert withdraw.status_code == 200 and withdraw.json()["consent"]["live_stream"] is False
    assert end.status_code == 200
    assert secure_client.get(f"/api/v1/sessions/{sid}", headers=_bearer(token)).status_code == 401
    assert "livekit room close failed" in caplog.text
    assert sid not in caplog.text


def test_default_controller_is_noop_and_logs_no_session_id(
    caplog: pytest.LogCaptureFixture,
) -> None:
    controller = NoLiveKitRoomController()
    with caplog.at_level(logging.INFO, logger="app.services.livekit.room_control"):
        assert close_room_safely(controller, "assist-secret-session-id", reason="session_ended")
    assert controller.skipped == 1 and controller.configured is False
    assert "secret-session-id" not in caplog.text


def test_room_control_module_loads_no_network_client_at_import() -> None:
    """The default (no-op) path must not import or touch any network client.

    The real LiveKit adapter imports aiohttp/livekit lazily inside its constructor,
    which is only reached when LIVEKIT_ROOM_CONTROL=livekit is selected.
    """
    import ast

    import app.services.livekit.room_control as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    top_level = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_level |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            top_level.add(node.module.split(".")[0])
    assert top_level.isdisjoint({"livekit", "aiohttp", "httpx", "requests"})


def test_lifespan_installs_noop_controller(monkeypatch: pytest.MonkeyPatch) -> None:
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app):
        assert isinstance(get_room_controller(), NoLiveKitRoomController)
    get_settings.cache_clear()


def test_streaming_without_room_controller_logs_warning(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    app = create_app()
    with caplog.at_level(logging.WARNING, logger="app.main"):
        with TestClient(app):
            pass
    get_settings.cache_clear()
    assert "will NOT disconnect participants" in caplog.text


def test_media_consent_withdrawn_helper() -> None:
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    on = ConsentRecord(policy_version="t", camera=True, microphone=True, live_stream=True, recorded_at=now)
    assert media_consent_withdrawn(on, on.model_copy(update={"microphone": False}))
    assert not media_consent_withdrawn(on, on)
    off = on.model_copy(update={"camera": False, "microphone": False, "live_stream": False})
    assert not media_consent_withdrawn(off, on)


# ----- 3. restart behaviour (documented limitation) ------------------------------


def test_credentials_do_not_survive_backend_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    """In-memory registry: a restart invalidates every credential (F9). Clients
    must treat the resulting 401 as 'start a new session'."""
    get_settings.cache_clear()
    with TestClient(create_app()) as first:
        body = first.post("/api/v1/sessions", json={"consent": FULL}).json()
    sid, token = body["session"]["session_id"], body["credential"]["access_token"]
    with TestClient(create_app()) as restarted:
        response = restarted.get(f"/api/v1/sessions/{sid}", headers=_bearer(token))
    get_settings.cache_clear()
    assert response.status_code == 401
    assert response.json()["error"] == "unauthorized"


# ----- 4. consent withdrawal scope (current policy, D17) -------------------------


def test_consent_withdrawal_scope_current_policy(
    secure_client: TestClient, rooms: RecordingRooms, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Withdrawal blocks new LiveKit tokens and closes the room, but it does NOT
    revoke credentials: the owner and existing viewers keep read access to
    session status, frame metadata and Q&A history until the session ends.
    Whether withdrawal should also revoke viewers or block reads is D17."""
    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s" * 32)
    monkeypatch.setenv("LIVEKIT_URL", "wss://livekit.test.invalid")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()

    sid, owner = _start(secure_client)
    viewer = secure_client.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=_bearer(owner)).json()[
        "credential"
    ]["access_token"]
    none = {"policy_version": "t", "camera": False, "microphone": False, "live_stream": False}
    assert secure_client.put(f"/api/v1/sessions/{sid}/consent", json=none, headers=_bearer(owner)).status_code == 200

    lk = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_bearer(owner)
    )
    assert lk.status_code == 403 and lk.json()["error"] == "consent_required"
    assert rooms.calls == [(f"assist-{sid}", "consent_withdrawn")]
    for token in (owner, viewer):
        assert secure_client.get("/api/v1/history", params={"session_id": sid}, headers=_bearer(token)).status_code == 200
