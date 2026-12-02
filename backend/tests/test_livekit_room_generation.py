"""Old-token rejoin regression tests (D20/D21) for per-consent-generation rooms.

``LiveKitServerModel`` is a MODEL of LiveKit's documented join rules, not LiveKit.
It verifies backend-issued JWTs with the real livekit-api TokenVerifier, requires
the token's room grant to equal the room being joined, honours an
``auto_create`` switch, and serves as the RoomService backend for the room
controller. Passing these tests shows the backend issues tokens and rooms so that
an old token cannot reach the current room. It does NOT prove a real LiveKit
server enforces the same rules (that needs the §7 checks on a self-hosted server).
"""

from __future__ import annotations

import time
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from livekit.api import TokenVerifier
from tests.fixtures.livekit_errors import twirp_error as TwirpError

from app.api.deps import get_room_controller
from app.config import get_settings
from app.schemas.sessions import ConsentInput
from app.services.livekit.room_control import LiveKitRoomController
from app.services.sessions.registry import InMemorySessionRegistry, derive_room_name
from tests.conftest import FakeClock

API_KEY = "API_generation_test_key"
API_SECRET = "generation_test_secret_at_least_32_chars"
FULL = {"policy_version": "t", "camera": True, "microphone": True, "live_stream": True}


class JoinRejected(Exception):
    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


class LiveKitServerModel:
    def __init__(self, *, auto_create: bool, leeway_seconds: float = 0.0) -> None:
        self.auto_create = auto_create
        self.leeway_seconds = leeway_seconds  # real servers allow some clock skew (unverified)
        self.rooms: dict[str, set[str]] = {}
        self.created: list[str] = []
        self.deleted: list[str] = []

    # RoomService port used by LiveKitRoomController
    async def delete_room(self, room_name: str) -> None:
        self.deleted.append(room_name)
        if self.rooms.pop(room_name, None) is None:
            raise TwirpError("not_found", "room not found")

    async def create_room(self, room_name: str, *, max_participants: int, empty_timeout: int) -> None:
        if room_name in self.rooms:
            raise TwirpError("already_exists", "exists")
        self.created.append(room_name)
        self.rooms[room_name] = set()

    async def aclose(self) -> None:
        return None

    # client join (what a LiveKit SDK does with a token)
    def join(self, token: str, room_name: str) -> str:
        try:
            claims = TokenVerifier(
                API_KEY, API_SECRET, leeway=timedelta(seconds=self.leeway_seconds)
            ).verify(token)
        except Exception as exc:  # expired / bad signature
            raise JoinRejected("invalid_token") from exc
        if claims.video is None or not claims.video.room_join or claims.video.room != room_name:
            raise JoinRejected("room_grant_mismatch")
        if room_name not in self.rooms:
            if not self.auto_create:
                raise JoinRejected("room_not_found")
            self.rooms[room_name] = set()
        self.rooms[room_name].add(claims.identity)
        return claims.identity

    def participants(self, room_name: str) -> set[str]:
        return set(self.rooms.get(room_name, set()))


@pytest.fixture
def streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVEKIT_URL", "wss://lk.test.invalid")
    monkeypatch.setenv("LIVEKIT_API_KEY", API_KEY)
    monkeypatch.setenv("LIVEKIT_API_SECRET", API_SECRET)
    monkeypatch.setenv("LIVEKIT_TOKEN_TTL_SECONDS", "900")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")  # dev-only test of the token path
    get_settings.cache_clear()


def _server(client: TestClient, *, auto_create: bool) -> LiveKitServerModel:
    model = LiveKitServerModel(auto_create=auto_create)
    controller = LiveKitRoomController(lambda: model, timeout_seconds=1.0, max_participants=4)
    client.app.dependency_overrides[get_room_controller] = lambda: controller
    return model


@pytest.fixture
def lk(secure_client: TestClient, streaming: None) -> LiveKitServerModel:
    return _server(secure_client, auto_create=False)


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _start(client: TestClient) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": FULL}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _viewer(client: TestClient, sid: str, owner: str) -> str:
    return client.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=_bearer(owner)).json()[
        "credential"
    ]["access_token"]


def _lk_token(client: TestClient, sid: str, credential: str, role: str) -> dict:
    response = client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": role}, headers=_bearer(credential)
    )
    assert response.status_code == 200, response.text
    return response.json()


def _consent(client: TestClient, sid: str, owner: str, **changes: bool):
    return client.put(f"/api/v1/sessions/{sid}/consent", json={**FULL, **changes}, headers=_bearer(owner))


# ----- consent withdrawal and room recreation -----------------------------------


def test_withdrawal_retires_room_and_disconnects_participants(
    secure_client: TestClient, lk: LiveKitServerModel
) -> None:
    sid, owner = _start(secure_client)
    viewer = _viewer(secure_client, sid, owner)
    pub = _lk_token(secure_client, sid, owner, "publisher")
    sub = _lk_token(secure_client, sid, viewer, "viewer")
    lk.join(pub["token"], pub["room_name"])
    lk.join(sub["token"], sub["room_name"])
    assert len(lk.participants(f"assist-{sid}")) == 2

    response = _consent(secure_client, sid, owner, live_stream=False)
    assert response.status_code == 200
    assert response.json()["room_name"] == f"assist-{sid}-g1"
    assert lk.deleted == [f"assist-{sid}"]
    assert lk.participants(f"assist-{sid}") == set()


def test_regrant_recreates_only_the_new_generation_room(
    secure_client: TestClient, lk: LiveKitServerModel
) -> None:
    sid, owner = _start(secure_client)
    first = _lk_token(secure_client, sid, owner, "publisher")
    _consent(secure_client, sid, owner, camera=False)
    _consent(secure_client, sid, owner)
    second = _lk_token(secure_client, sid, owner, "publisher")
    assert (first["room_name"], second["room_name"]) == (f"assist-{sid}", f"assist-{sid}-g1")
    assert lk.created == [f"assist-{sid}", f"assist-{sid}-g1"]
    lk.join(second["token"], second["room_name"])


@pytest.mark.parametrize("field", ["camera", "microphone", "live_stream"])
def test_every_media_withdrawal_starts_a_new_generation(
    secure_client: TestClient, lk: LiveKitServerModel, field: str
) -> None:
    sid, owner = _start(secure_client)
    assert _consent(secure_client, sid, owner, **{field: False}).json()["room_name"] == f"assist-{sid}-g1"


@pytest.mark.parametrize(
    "change",
    [{}, {"policy_version": "t2"}],
)
def test_non_withdrawing_changes_keep_the_room(
    secure_client: TestClient, lk: LiveKitServerModel, change: dict
) -> None:
    sid, owner = _start(secure_client)
    response = secure_client.put(f"/api/v1/sessions/{sid}/consent", json={**FULL, **change}, headers=_bearer(owner))
    assert response.json()["room_name"] == f"assist-{sid}"
    assert lk.deleted == []


def test_granting_more_consent_keeps_the_room(secure_client: TestClient, lk: LiveKitServerModel) -> None:
    body = secure_client.post(
        "/api/v1/sessions", json={"consent": {"policy_version": "t", "camera": True, "live_stream": True}}
    ).json()
    sid, owner = body["session"]["session_id"], body["credential"]["access_token"]
    assert _consent(secure_client, sid, owner).json()["room_name"] == f"assist-{sid}"


def test_generations_accumulate_and_previous_room_is_closed_each_time(
    secure_client: TestClient, lk: LiveKitServerModel
) -> None:
    sid, owner = _start(secure_client)
    for n in (1, 2, 3):
        assert _consent(secure_client, sid, owner, microphone=False).json()["room_name"] == f"assist-{sid}-g{n}"
        _consent(secure_client, sid, owner)
    assert lk.deleted == [f"assist-{sid}", f"assist-{sid}-g1", f"assist-{sid}-g2"]


# ----- old-token rejection -------------------------------------------------------


def test_old_viewer_token_cannot_join_the_new_room(
    secure_client: TestClient, lk: LiveKitServerModel
) -> None:
    sid, owner = _start(secure_client)
    viewer = _viewer(secure_client, sid, owner)
    old_sub = _lk_token(secure_client, sid, viewer, "viewer")
    _consent(secure_client, sid, owner, live_stream=False)
    _consent(secure_client, sid, owner)
    new_pub = _lk_token(secure_client, sid, owner, "publisher")
    lk.join(new_pub["token"], new_pub["room_name"])
    with pytest.raises(JoinRejected) as exc:
        lk.join(old_sub["token"], new_pub["room_name"])
    assert exc.value.reason == "room_grant_mismatch"


def test_old_token_cannot_rejoin_retired_room_when_auto_create_is_off(
    secure_client: TestClient, lk: LiveKitServerModel
) -> None:
    sid, owner = _start(secure_client)
    old = _lk_token(secure_client, sid, owner, "publisher")
    _consent(secure_client, sid, owner, camera=False)
    with pytest.raises(JoinRejected) as exc:
        lk.join(old["token"], old["room_name"])
    assert exc.value.reason == "room_not_found"


def test_with_auto_create_on_old_viewer_reaches_only_an_empty_retired_room(
    secure_client: TestClient, streaming: None
) -> None:
    """Defense without auto_create=false: the retired room is recreated empty by the
    old token, but the owner's current stream lives in the new-generation room."""
    lk = _server(secure_client, auto_create=True)
    sid, owner = _start(secure_client)
    viewer = _viewer(secure_client, sid, owner)
    old_sub = _lk_token(secure_client, sid, viewer, "viewer")
    _consent(secure_client, sid, owner, live_stream=False)
    _consent(secure_client, sid, owner)
    new_pub = _lk_token(secure_client, sid, owner, "publisher")
    lk.join(new_pub["token"], new_pub["room_name"])
    viewer_identity = lk.join(old_sub["token"], old_sub["room_name"])
    assert lk.participants(old_sub["room_name"]) == {viewer_identity}
    assert f"mobile-{sid}" not in lk.participants(old_sub["room_name"])
    assert f"mobile-{sid}" in lk.participants(new_pub["room_name"])


def test_old_room_name_cannot_be_requested_back(secure_client: TestClient, lk: LiveKitServerModel) -> None:
    sid, owner = _start(secure_client)
    _consent(secure_client, sid, owner, camera=False)
    _consent(secure_client, sid, owner)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": sid, "role": "publisher", "room_name": f"assist-{sid}"},
        headers=_bearer(owner),
    )
    assert response.status_code == 403 and response.json()["error"] == "room_not_permitted"


def test_existing_viewer_is_readmitted_only_to_the_new_room_after_regrant(
    secure_client: TestClient, lk: LiveKitServerModel
) -> None:
    """Current policy (D17): withdrawal does not revoke viewer credentials, so a
    viewer can obtain a token for the new generation after the owner re-grants."""
    sid, owner = _start(secure_client)
    viewer = _viewer(secure_client, sid, owner)
    _consent(secure_client, sid, owner, live_stream=False)
    blocked = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "viewer"}, headers=_bearer(viewer)
    )
    assert blocked.status_code == 403 and blocked.json()["error"] == "consent_required"
    _consent(secure_client, sid, owner)
    assert _lk_token(secure_client, sid, viewer, "viewer")["room_name"] == f"assist-{sid}-g1"


# ----- session isolation -------------------------------------------------------


def test_generations_are_per_session(secure_client: TestClient, lk: LiveKitServerModel) -> None:
    a, a_owner = _start(secure_client)
    b, b_owner = _start(secure_client)
    b_pub = _lk_token(secure_client, b, b_owner, "publisher")
    lk.join(b_pub["token"], b_pub["room_name"])
    _consent(secure_client, a, a_owner, camera=False)
    assert secure_client.get(f"/api/v1/sessions/{b}", headers=_bearer(b_owner)).json()["room_name"] == f"assist-{b}"
    assert lk.participants(f"assist-{b}") == {f"mobile-{b}"}
    assert lk.deleted == [f"assist-{a}"]


def test_tokens_never_cross_sessions(secure_client: TestClient, lk: LiveKitServerModel) -> None:
    a, a_owner = _start(secure_client)
    b, b_owner = _start(secure_client)
    a_pub = _lk_token(secure_client, a, a_owner, "publisher")
    _lk_token(secure_client, b, b_owner, "publisher")
    with pytest.raises(JoinRejected):
        lk.join(a_pub["token"], f"assist-{b}")
    _consent(secure_client, b, b_owner, camera=False)
    with pytest.raises(JoinRejected):
        lk.join(a_pub["token"], f"assist-{b}-g1")


# ----- expiry and end ------------------------------------------------------------


def test_expired_session_gets_no_tokens(
    secure_client: TestClient, lk: LiveKitServerModel, fake_clock: FakeClock
) -> None:
    sid, owner = _start(secure_client)
    fake_clock.advance(3601)
    response = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_bearer(owner)
    )
    assert response.status_code == 401
    assert lk.created == []


def test_livekit_token_expires_with_the_session(
    secure_client: TestClient, lk: LiveKitServerModel, fake_clock: FakeClock
) -> None:
    sid, owner = _start(secure_client)
    fake_clock.advance(3600 - 1)  # 1 s of session left
    token = _lk_token(secure_client, sid, owner, "publisher")
    time.sleep(2.2)  # JWT exp is wall-clock based
    with pytest.raises(JoinRejected) as exc:
        lk.join(token["token"], token["room_name"])
    assert exc.value.reason == "invalid_token"


def test_expired_token_is_accepted_within_clock_skew_leeway(
    secure_client: TestClient, streaming: None, fake_clock: FakeClock
) -> None:
    """Documents a limit of short TTLs (D20): with a verifier leeway (livekit-api's
    TokenVerifier defaults to 60 s; the real server's value is unverified), a token
    stays usable after its exp. Generation rooms, not TTLs, close the rejoin gap."""
    model = LiveKitServerModel(auto_create=False, leeway_seconds=60)
    controller = LiveKitRoomController(lambda: model, timeout_seconds=1.0)
    secure_client.app.dependency_overrides[get_room_controller] = lambda: controller
    sid, owner = _start(secure_client)
    fake_clock.advance(3600 - 1)
    token = _lk_token(secure_client, sid, owner, "publisher")
    time.sleep(2.2)
    model.join(token["token"], token["room_name"])  # accepted despite exp in the past


def test_end_closes_current_generation_and_blocks_tokens(
    secure_client: TestClient, lk: LiveKitServerModel
) -> None:
    sid, owner = _start(secure_client)
    _consent(secure_client, sid, owner, camera=False)
    _consent(secure_client, sid, owner)
    pub = _lk_token(secure_client, sid, owner, "publisher")
    lk.join(pub["token"], pub["room_name"])
    assert secure_client.post(f"/api/v1/sessions/{sid}/end", headers=_bearer(owner)).status_code == 200
    assert lk.deleted[-1] == f"assist-{sid}-g1"
    assert lk.participants(f"assist-{sid}-g1") == set()
    with pytest.raises(JoinRejected):
        lk.join(pub["token"], pub["room_name"])  # auto_create off: closed room stays closed


# ----- compatibility, audit and registry ------------------------------------------


def test_generation_zero_room_name_is_unchanged(secure_client: TestClient) -> None:
    body = secure_client.post("/api/v1/sessions", json={"consent": FULL}).json()
    assert body["session"]["room_name"] == f"assist-{body['session']['session_id']}"


def test_generation_is_audited_as_a_count(fake_clock: FakeClock) -> None:
    registry = InMemorySessionRegistry(
        session_ttl_seconds=600, viewer_grant_ttl_seconds=60, max_viewer_grants=1, clock=fake_clock
    )
    session, _ = registry.create_session(ConsentInput(**FULL))
    registry.update_consent(session.session_id, ConsentInput(**{**FULL, "camera": False}))
    registry.update_consent(session.session_id, ConsentInput(**FULL))
    updates = [e.details for e in registry.audit_events(session.session_id) if e.action == "consent_updated"]
    assert updates == [{"room_generation": 1}, {}]


def test_derived_names_are_accepted_by_the_room_controller() -> None:
    from app.services.livekit.room_control import _ROOM_NAME

    sid = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")
    for generation in (0, 1, 9, 10, 123456):
        assert _ROOM_NAME.fullmatch(derive_room_name(sid, generation))
    for bad in (f"assist-{sid}-g0", f"assist-{sid}-g01", f"assist-{sid}-g", f"assist-{sid}-g1234567"):
        assert not _ROOM_NAME.fullmatch(bad)


def test_streaming_still_disabled_by_default() -> None:
    from app.config import Settings

    assert Settings(_env_file=None).media_streaming_enabled is False
