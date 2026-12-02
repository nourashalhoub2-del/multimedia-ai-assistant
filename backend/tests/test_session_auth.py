"""Session-bound authentication, consent and authorization tests.

Covers: missing credentials, invalid credentials, cross-session access, role
restrictions, consent enforcement, expiry, revocation and LiveKit binding.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from livekit.api import TokenVerifier

from app.config import LEGACY_AUTH_ACK_VALUE, get_settings
from app.main import create_app
from app.services.sessions.registry import InMemorySessionRegistry
from app.services.storage.memory_store import MemoryStore
from tests.conftest import FakeClock
from tests.fixtures.evidence import sample_evidence

TEST_API_KEY = "API_test_key_for_pytest_only"
TEST_API_SECRET = "test_secret_must_be_at_least_32_characters_long"
TEST_LIVEKIT_URL = "wss://livekit.test.invalid"

FULL_CONSENT = {
    "policy_version": "test-v1",
    "camera": True,
    "microphone": True,
    "live_stream": True,
    "media_persistence": False,
}


@pytest.fixture
def livekit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", TEST_API_KEY)
    monkeypatch.setenv("LIVEKIT_API_SECRET", TEST_API_SECRET)
    monkeypatch.setenv("LIVEKIT_URL", TEST_LIVEKIT_URL)
    monkeypatch.setenv("LIVEKIT_TOKEN_TTL_SECONDS", "900")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_session(
    client: TestClient, consent: dict[str, Any] | None = None
) -> tuple[str, str]:
    response = client.post(
        "/api/v1/sessions", json={"consent": consent or FULL_CONSENT}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _viewer_token(client: TestClient, session_id: str, owner_token: str) -> str:
    response = client.post(
        f"/api/v1/sessions/{session_id}/viewer-grants", headers=_auth(owner_token)
    )
    assert response.status_code == 201, response.text
    assert response.json()["credential"]["role"] == "viewer"
    return response.json()["credential"]["access_token"]


def _protected_calls(session_id: str) -> list[tuple[str, str, dict[str, Any]]]:
    """(method, path, kwargs) for every session-scoped route."""
    return [
        (
            "POST",
            "/api/v1/questions",
            {"json": {"session_id": session_id, "question_text": "Hi?", "language": "en"}},
        ),
        ("GET", "/api/v1/frames", {"params": {"session_id": session_id}}),
        ("GET", "/api/v1/history", {"params": {"session_id": session_id}}),
        (
            "POST",
            "/api/v1/livekit/token",
            {"json": {"session_id": session_id, "role": "publisher"}},
        ),
        ("GET", f"/api/v1/sessions/{session_id}", {}),
        ("PUT", f"/api/v1/sessions/{session_id}/consent", {"json": FULL_CONSENT}),
        ("POST", f"/api/v1/sessions/{session_id}/viewer-grants", {}),
        ("POST", f"/api/v1/sessions/{session_id}/end", {}),
    ]


def _call(
    client: TestClient,
    method: str,
    path: str,
    kwargs: dict[str, Any],
    headers: dict[str, str] | None = None,
):
    return client.request(method, path, headers=headers or {}, **kwargs)


# --------------------------------------------------------------------------
# Session creation and consent recording
# --------------------------------------------------------------------------


def test_create_session_returns_owner_credential_and_records_consent(
    secure_client: TestClient, session_registry: InMemorySessionRegistry
) -> None:
    response = secure_client.post("/api/v1/sessions", json={"consent": FULL_CONSENT})
    assert response.status_code == 201
    body = response.json()
    session = body["session"]
    credential = body["credential"]

    assert session["status"] == "active"
    assert session["room_name"] == f"assist-{session['session_id']}"
    assert session["consent"]["camera"] is True
    assert session["consent"]["media_persistence"] is False
    assert session["consent"]["policy_version"] == "test-v1"
    assert session["consent"]["recorded_at"]
    assert credential["role"] == "owner"
    assert credential["token_type"] == "bearer"
    assert credential["expires_at"] == session["expires_at"]

    # Only a hash of the credential is stored server-side.
    token = credential["access_token"]
    stored_keys = list(session_registry._credentials.keys())  # noqa: SLF001
    assert token not in stored_keys
    assert all(len(key) == 64 for key in stored_keys)


def test_consent_defaults_to_false(secure_client: TestClient) -> None:
    response = secure_client.post(
        "/api/v1/sessions", json={"consent": {"policy_version": "test-v1"}}
    )
    assert response.status_code == 201
    consent = response.json()["session"]["consent"]
    assert consent["camera"] is False
    assert consent["microphone"] is False
    assert consent["live_stream"] is False


@pytest.mark.parametrize(
    "payload",
    [
        {"consent": {**FULL_CONSENT, "media_persistence": True}},
        {"consent": {**FULL_CONSENT, "face_recognition": True}},
        {"consent": {"camera": True}},
        {},
    ],
)
def test_create_session_rejects_invalid_consent(
    secure_client: TestClient, payload: dict[str, Any]
) -> None:
    response = secure_client.post("/api/v1/sessions", json=payload)
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"


# --------------------------------------------------------------------------
# Missing credentials
# --------------------------------------------------------------------------


@pytest.mark.parametrize("index", range(8))
def test_missing_credentials_return_401(secure_client: TestClient, index: int) -> None:
    session_id, _ = _create_session(secure_client)
    method, path, kwargs = _protected_calls(session_id)[index]
    response = _call(secure_client, method, path, kwargs)
    assert response.status_code == 401, (method, path, response.text)
    assert response.json()["error"] == "unauthorized"
    assert response.headers["www-authenticate"] == "Bearer"


def test_missing_credentials_do_not_create_history(
    secure_client: TestClient, session_registry: InMemorySessionRegistry
) -> None:
    session_id, owner = _create_session(secure_client)
    secure_client.post(
        "/api/v1/questions",
        json={"session_id": session_id, "question_text": "Hi?", "language": "en"},
    )
    history = secure_client.get(
        "/api/v1/history", params={"session_id": session_id}, headers=_auth(owner)
    )
    assert history.status_code == 200
    assert history.json()["items"] == []


# --------------------------------------------------------------------------
# Invalid credentials
# --------------------------------------------------------------------------

INVALID_HEADERS = [
    {"Authorization": "Bearer vs_not-a-real-token"},
    {"Authorization": "Bearer not-even-prefixed"},
    {"Authorization": "Bearer "},
    {"Authorization": "Basic dXNlcjpwYXNz"},
    {"Authorization": "vs_token-without-scheme"},
]


@pytest.mark.parametrize("headers", INVALID_HEADERS)
@pytest.mark.parametrize("index", range(8))
def test_invalid_credentials_return_401(
    secure_client: TestClient, headers: dict[str, str], index: int
) -> None:
    session_id, _ = _create_session(secure_client)
    method, path, kwargs = _protected_calls(session_id)[index]
    response = _call(secure_client, method, path, kwargs, headers)
    assert response.status_code == 401, (method, path, headers)
    assert response.json()["error"] == "unauthorized"


@pytest.mark.parametrize("headers", INVALID_HEADERS)
def test_legacy_mode_still_rejects_supplied_invalid_credentials(
    client: TestClient, headers: dict[str, str]
) -> None:
    """Legacy mode tolerates an absent header only; a bad one is never ignored."""
    response = client.get(
        "/api/v1/history",
        params={"session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7"},
        headers=headers,
    )
    assert response.status_code == 401


def test_legacy_mode_enforces_supplied_valid_credentials(client: TestClient) -> None:
    session_a, owner_a = _create_session(client)
    session_b, _ = _create_session(client)
    response = client.get(
        "/api/v1/history", params={"session_id": session_b}, headers=_auth(owner_a)
    )
    assert response.status_code == 403


# --------------------------------------------------------------------------
# Cross-session access
# --------------------------------------------------------------------------


@pytest.mark.parametrize("index", range(8))
def test_cross_session_access_returns_403(
    secure_client: TestClient, index: int
) -> None:
    _, owner_a = _create_session(secure_client)
    session_b, _ = _create_session(secure_client)
    method, path, kwargs = _protected_calls(session_b)[index]
    response = _call(secure_client, method, path, kwargs, _auth(owner_a))
    assert response.status_code == 403, (method, path, response.text)
    assert response.json()["error"] == "forbidden"


def test_cross_session_viewer_cannot_read_other_session(
    secure_client: TestClient,
) -> None:
    session_a, owner_a = _create_session(secure_client)
    session_b, _ = _create_session(secure_client)
    viewer_a = _viewer_token(secure_client, session_a, owner_a)
    for path in ("/api/v1/frames", "/api/v1/history"):
        response = secure_client.get(
            path, params={"session_id": session_b}, headers=_auth(viewer_a)
        )
        assert response.status_code == 403


def test_session_data_is_isolated_between_authorized_sessions(
    secure_client: TestClient, memory_store: MemoryStore
) -> None:
    from uuid import UUID, uuid4

    session_a, owner_a = _create_session(secure_client)
    session_b, owner_b = _create_session(secure_client)
    memory_store.add_frame(
        sample_evidence(session_id=UUID(session_a), frame_id=uuid4(), ocr_text="A-ONLY")
    )

    own = secure_client.get(
        "/api/v1/frames", params={"session_id": session_a}, headers=_auth(owner_a)
    )
    other = secure_client.get(
        "/api/v1/frames", params={"session_id": session_b}, headers=_auth(owner_b)
    )
    assert own.json()["frames"][0]["ocr_preview"] == ["A-ONLY"]
    assert other.json()["frames"] == []


# --------------------------------------------------------------------------
# Role restrictions
# --------------------------------------------------------------------------


def test_owner_can_ask_and_viewer_can_read_history(
    secure_client: TestClient, memory_store: MemoryStore
) -> None:
    from uuid import UUID, uuid4

    session_id, owner = _create_session(secure_client)
    memory_store.add_frame(
        sample_evidence(session_id=UUID(session_id), frame_id=uuid4())
    )
    viewer = _viewer_token(secure_client, session_id, owner)

    ask = secure_client.post(
        "/api/v1/questions",
        json={"session_id": session_id, "question_text": "What did the sign say?", "language": "en"},
        headers=_auth(owner),
    )
    assert ask.status_code == 200
    assert ask.json()["session_id"] == session_id

    history = secure_client.get(
        "/api/v1/history", params={"session_id": session_id}, headers=_auth(viewer)
    )
    assert history.status_code == 200
    assert history.json()["items"][0]["answer_id"] == ask.json()["answer_id"]

    frames = secure_client.get(
        "/api/v1/frames", params={"session_id": session_id}, headers=_auth(viewer)
    )
    assert frames.status_code == 200
    status = secure_client.get(f"/api/v1/sessions/{session_id}", headers=_auth(viewer))
    assert status.status_code == 200


@pytest.mark.parametrize(
    ("method", "suffix", "kwargs"),
    [
        ("POST", "questions", None),
        ("PUT", "consent", {"json": FULL_CONSENT}),
        ("POST", "viewer-grants", {}),
        ("POST", "end", {}),
    ],
)
def test_viewer_cannot_perform_owner_actions(
    secure_client: TestClient,
    method: str,
    suffix: str,
    kwargs: dict[str, Any] | None,
) -> None:
    session_id, owner = _create_session(secure_client)
    viewer = _viewer_token(secure_client, session_id, owner)
    if suffix == "questions":
        path = "/api/v1/questions"
        kwargs = {"json": {"session_id": session_id, "question_text": "Hi?", "language": "en"}}
    else:
        path = f"/api/v1/sessions/{session_id}/{suffix}"
    response = _call(secure_client, method, path, kwargs or {}, _auth(viewer))
    assert response.status_code == 403
    assert response.json()["error"] == "forbidden"


def test_viewer_cannot_get_publisher_token(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(secure_client)
    viewer = _viewer_token(secure_client, session_id, owner)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(viewer),
    )
    assert response.status_code == 403


def test_owner_cannot_get_viewer_token(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "viewer"},
        headers=_auth(owner),
    )
    assert response.status_code == 403


def test_viewer_grant_limit_returns_409(secure_client: TestClient) -> None:
    session_id, owner = _create_session(secure_client)
    _viewer_token(secure_client, session_id, owner)
    _viewer_token(secure_client, session_id, owner)
    response = secure_client.post(
        f"/api/v1/sessions/{session_id}/viewer-grants", headers=_auth(owner)
    )
    assert response.status_code == 409
    assert response.json()["error"] == "viewer_grant_limit"


# --------------------------------------------------------------------------
# LiveKit binding and consent
# --------------------------------------------------------------------------


def test_publisher_token_is_bound_to_session_identity_room_and_consent(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["room_name"] == f"assist-{session_id}"
    claims = TokenVerifier(TEST_API_KEY, TEST_API_SECRET).verify(body["token"])
    assert claims.identity == f"mobile-{session_id}"
    assert claims.video is not None
    assert claims.video.room == f"assist-{session_id}"
    assert claims.video.can_publish is True
    assert sorted(claims.video.can_publish_sources) == ["camera", "microphone"]


def test_publisher_token_without_microphone_consent_excludes_microphone(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(
        secure_client, {**FULL_CONSENT, "microphone": False}
    )
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 200
    claims = TokenVerifier(TEST_API_KEY, TEST_API_SECRET).verify(response.json()["token"])
    assert claims.video is not None
    assert claims.video.can_publish_sources == ["camera"]


def test_operator_token_can_publish_data_but_not_av(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(secure_client)
    viewer = _viewer_token(secure_client, session_id, owner)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "operator"},
        headers=_auth(viewer),
    )
    assert response.status_code == 200, response.text
    claims = TokenVerifier(TEST_API_KEY, TEST_API_SECRET).verify(response.json()["token"])
    assert claims.video is not None
    assert claims.video.can_publish is False
    assert claims.video.can_publish_data is True
    assert claims.video.can_subscribe is True
    assert claims.video.can_publish_sources == []


def test_viewer_token_cannot_publish_and_has_unique_identity(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(secure_client)
    identities = set()
    for _ in range(2):
        viewer = _viewer_token(secure_client, session_id, owner)
        response = secure_client.post(
            "/api/v1/livekit/token",
            json={"session_id": session_id, "role": "viewer"},
            headers=_auth(viewer),
        )
        assert response.status_code == 200
        claims = TokenVerifier(TEST_API_KEY, TEST_API_SECRET).verify(response.json()["token"])
        assert claims.video is not None
        assert claims.video.can_publish is False
        assert claims.video.can_publish_data is False
        assert claims.video.can_subscribe is True
        assert claims.identity.startswith(f"dashboard-{session_id}-")
        identities.add(claims.identity)
    assert len(identities) == 2


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        ({"room_name": "custom-room"}, "room_not_permitted"),
        ({"participant_identity": "attacker"}, "identity_not_permitted"),
    ],
)
def test_caller_selected_room_or_identity_rejected(
    secure_client: TestClient, livekit_env: None, extra: dict[str, str], error: str
) -> None:
    session_id, owner = _create_session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher", **extra},
        headers=_auth(owner),
    )
    assert response.status_code == 403
    assert response.json()["error"] == error


def test_matching_room_and_identity_are_accepted_for_compatibility(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={
            "session_id": session_id,
            "role": "publisher",
            "room_name": f"assist-{session_id}",
            "participant_identity": f"mobile-{session_id}",
        },
        headers=_auth(owner),
    )
    assert response.status_code == 200


@pytest.mark.parametrize("missing", ["camera", "live_stream"])
def test_publisher_token_requires_stream_consent(
    secure_client: TestClient, livekit_env: None, missing: str
) -> None:
    session_id, owner = _create_session(secure_client, {**FULL_CONSENT, missing: False})
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 403
    assert response.json()["error"] == "consent_required"


def test_consent_withdrawal_blocks_new_tokens(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _create_session(secure_client)
    viewer = _viewer_token(secure_client, session_id, owner)
    withdraw = secure_client.put(
        f"/api/v1/sessions/{session_id}/consent",
        json={**FULL_CONSENT, "live_stream": False},
        headers=_auth(owner),
    )
    assert withdraw.status_code == 200
    assert withdraw.json()["consent"]["live_stream"] is False

    for token, role in ((owner, "publisher"), (viewer, "viewer"), (viewer, "operator")):
        response = secure_client.post(
            "/api/v1/livekit/token",
            json={"session_id": session_id, "role": role},
            headers=_auth(token),
        )
        assert response.status_code == 403
        assert response.json()["error"] == "consent_required"


def _jwt_lifetime_seconds(token: str) -> int:
    import base64
    import json

    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return int(claims["exp"]) - int(claims["nbf"])


def test_livekit_ttl_capped_by_remaining_credential_lifetime(
    secure_client: TestClient, livekit_env: None, fake_clock: FakeClock
) -> None:
    session_id, owner = _create_session(secure_client)
    full = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert _jwt_lifetime_seconds(full.json()["token"]) == 900

    fake_clock.advance(3600 - 120)  # 2 minutes of session left; LiveKit TTL is 900s.
    capped = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert capped.status_code == 200
    assert _jwt_lifetime_seconds(capped.json()["token"]) == 120
    session = secure_client.get(f"/api/v1/sessions/{session_id}", headers=_auth(owner))
    assert capped.json()["expires_at"] == session.json()["expires_at"]


def test_livekit_unconfigured_still_requires_auth_first(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", "")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    session_id, owner = _create_session(secure_client)
    unauth = secure_client.post(
        "/api/v1/livekit/token", json={"session_id": session_id, "role": "publisher"}
    )
    assert unauth.status_code == 401
    authed = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert authed.status_code == 503


# --------------------------------------------------------------------------
# Expiry and revocation
# --------------------------------------------------------------------------


def test_expired_session_credentials_return_401(
    secure_client: TestClient, fake_clock: FakeClock
) -> None:
    session_id, owner = _create_session(secure_client)
    fake_clock.advance(3601)
    response = secure_client.get(
        "/api/v1/history", params={"session_id": session_id}, headers=_auth(owner)
    )
    assert response.status_code == 401
    assert response.json()["error"] == "session_expired"


def test_viewer_grant_expires_before_session(
    secure_client: TestClient, fake_clock: FakeClock
) -> None:
    session_id, owner = _create_session(secure_client)
    viewer = _viewer_token(secure_client, session_id, owner)
    fake_clock.advance(601)
    expired = secure_client.get(
        "/api/v1/history", params={"session_id": session_id}, headers=_auth(viewer)
    )
    assert expired.status_code == 401
    assert expired.json()["error"] == "credential_expired"
    still_ok = secure_client.get(
        "/api/v1/history", params={"session_id": session_id}, headers=_auth(owner)
    )
    assert still_ok.status_code == 200


def test_end_session_revokes_all_credentials(secure_client: TestClient) -> None:
    session_id, owner = _create_session(secure_client)
    viewer = _viewer_token(secure_client, session_id, owner)
    ended = secure_client.post(f"/api/v1/sessions/{session_id}/end", headers=_auth(owner))
    assert ended.status_code == 200
    assert ended.json()["status"] == "ended"
    assert ended.json()["ended_at"]

    for token in (owner, viewer):
        response = secure_client.get(
            "/api/v1/history", params={"session_id": session_id}, headers=_auth(token)
        )
        assert response.status_code == 401


# --------------------------------------------------------------------------
# Configuration guard and OpenAPI
# --------------------------------------------------------------------------


@pytest.mark.parametrize("env", ["production", "staging", "demo", ""])
def test_legacy_mode_refused_outside_development(
    monkeypatch: pytest.MonkeyPatch, env: str
) -> None:
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("SESSION_AUTH_MODE", "legacy")
    monkeypatch.setenv("SESSION_AUTH_LEGACY_ACK", LEGACY_AUTH_ACK_VALUE)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="only permitted when APP_ENV"):
            create_app()
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("ack", ["", "yes", "true", "local-development-only"])
def test_legacy_mode_requires_explicit_acknowledgement(
    monkeypatch: pytest.MonkeyPatch, ack: str
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "legacy")
    monkeypatch.setenv("SESSION_AUTH_LEGACY_ACK", ack)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="SESSION_AUTH_LEGACY_ACK"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_legacy_mode_cannot_be_combined_with_media_streaming(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "legacy")
    monkeypatch.setenv("SESSION_AUTH_LEGACY_ACK", LEGACY_AUTH_ACK_VALUE)
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="MEDIA_STREAMING_ENABLED"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_legacy_bypass_closes_if_settings_change_after_startup(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Request-time check is independent of the startup guard (fail closed)."""
    monkeypatch.setenv("SESSION_AUTH_LEGACY_ACK", "")
    get_settings.cache_clear()
    response = client.get(
        "/api/v1/history", params={"session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7"}
    )
    assert response.status_code == 401


def test_example_env_file_cannot_enable_legacy_or_streaming() -> None:
    from pathlib import Path

    example = (Path(__file__).resolve().parents[2] / ".env.example").read_text(
        encoding="utf-8"
    )
    lines = {
        line.split("=", 1)[0].strip(): line.split("=", 1)[1].strip()
        for line in example.splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    }
    assert lines.get("SESSION_AUTH_MODE") == "enforced"
    assert lines.get("MEDIA_STREAMING_ENABLED") == "false"
    assert "SESSION_AUTH_LEGACY_ACK" not in lines


@pytest.mark.parametrize("env", ["production", "staging"])
def test_media_streaming_refused_outside_development(
    monkeypatch: pytest.MonkeyPatch, env: str
) -> None:
    monkeypatch.setenv("APP_ENV", env)
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="MEDIA_STREAMING_ENABLED"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_media_streaming_disabled_by_default(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", TEST_API_KEY)
    monkeypatch.setenv("LIVEKIT_API_SECRET", TEST_API_SECRET)
    monkeypatch.setenv("LIVEKIT_URL", TEST_LIVEKIT_URL)
    monkeypatch.delenv("MEDIA_STREAMING_ENABLED", raising=False)
    get_settings.cache_clear()
    session_id, owner = _create_session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 503
    assert response.json()["error"] == "streaming_disabled"
    assert "token" not in response.json()


def test_no_frame_ingestion_route_is_exposed(secure_client: TestClient) -> None:
    paths = secure_client.get("/openapi.json").json()["paths"]
    assert "/api/v1/frames/process" not in paths
    assert all(
        "post" not in ops and "put" not in ops
        for path, ops in paths.items()
        if path.startswith("/api/v1/frames")
    )


def test_default_auth_mode_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SESSION_AUTH_MODE", raising=False)
    monkeypatch.delenv("MEDIA_STREAMING_ENABLED", raising=False)
    from app.config import Settings

    defaults = Settings(_env_file=None)
    assert defaults.session_auth_mode == "enforced"
    assert defaults.media_streaming_enabled is False
    assert defaults.legacy_auth_allowed is False


def test_openapi_declares_bearer_security_scheme(secure_client: TestClient) -> None:
    spec = secure_client.get("/openapi.json").json()
    schemes = spec["components"]["securitySchemes"]
    assert schemes["SessionBearer"]["scheme"] == "bearer"
    assert "/api/v1/sessions" in spec["paths"]
    assert "security" in spec["paths"]["/api/v1/questions"]["post"]
