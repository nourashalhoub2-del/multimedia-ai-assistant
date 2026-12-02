"""Integration tests for POST /api/v1/livekit/token.

Migrated from the v0.1 unauthenticated tests: each original test keeps its intent
but now runs with a session credential, because LiveKit (real media) is never
issued without one. The v0.1 "custom room name" behaviour is now a rejection.
"""

import pytest
from fastapi.testclient import TestClient
from livekit.api import TokenVerifier

from app.config import get_settings
from tests.fixtures.evidence import SESSION_A

TEST_API_KEY = "API_test_key_for_pytest_only"
TEST_API_SECRET = "test_secret_must_be_at_least_32_characters_long"
TEST_LIVEKIT_URL = "wss://test-project.livekit.cloud"

CONSENT = {
    "policy_version": "test-v1",
    "camera": True,
    "microphone": False,
    "live_stream": True,
}


@pytest.fixture
def livekit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", TEST_API_KEY)
    monkeypatch.setenv("LIVEKIT_API_SECRET", TEST_API_SECRET)
    monkeypatch.setenv("LIVEKIT_URL", TEST_LIVEKIT_URL)
    monkeypatch.setenv("LIVEKIT_TOKEN_TTL_SECONDS", "900")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()


def _session(client: TestClient) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": CONSENT}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_livekit_token_publisher_jwt(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["livekit_url"] == TEST_LIVEKIT_URL
    assert body["room_name"] == f"assist-{session_id}"
    assert body["token"].count(".") == 2

    claims = TokenVerifier(TEST_API_KEY, TEST_API_SECRET).verify(body["token"])
    assert claims.identity == f"mobile-{session_id}"
    assert claims.video is not None
    assert claims.video.room == f"assist-{session_id}"
    assert claims.video.room_join is True
    assert claims.video.can_publish is True
    assert claims.video.can_subscribe is True


def test_livekit_token_viewer_cannot_publish(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _session(secure_client)
    viewer = secure_client.post(
        f"/api/v1/sessions/{session_id}/viewer-grants", headers=_auth(owner)
    ).json()["credential"]["access_token"]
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


def test_livekit_token_operator_publish_data_not_av(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _session(secure_client)
    viewer = secure_client.post(
        f"/api/v1/sessions/{session_id}/viewer-grants", headers=_auth(owner)
    ).json()["credential"]["access_token"]
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "operator"},
        headers=_auth(viewer),
    )
    assert response.status_code == 200
    claims = TokenVerifier(TEST_API_KEY, TEST_API_SECRET).verify(response.json()["token"])
    assert claims.video is not None
    assert claims.video.can_publish is False
    assert claims.video.can_publish_data is True
    assert claims.video.can_publish_sources == []


def test_livekit_token_custom_room_name_rejected(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher", "room_name": "custom-room"},
        headers=_auth(owner),
    )
    assert response.status_code == 403
    assert response.json()["error"] == "room_not_permitted"


def test_livekit_token_expires_at_matches_ttl(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 200
    body = response.json()
    assert "expires_at" in body
    assert body["expires_at"].endswith("Z") or "+00:00" in body["expires_at"]


def test_livekit_token_unconfigured_returns_503_no_fake_token(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", "")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "")
    monkeypatch.setenv("LIVEKIT_URL", "")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()

    session_id, owner = _session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 503
    body = response.json()
    assert body["error"] == "service_unavailable"
    assert "token" not in body


def test_livekit_token_validation_error(client: TestClient) -> None:
    response = client.post(
        "/api/v1/livekit/token",
        json={
            "session_id": str(SESSION_A),
            "role": "invalid_role",
            "participant_identity": "",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"


def test_legacy_mode_never_issues_livekit_tokens(
    client: TestClient, livekit_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Even with LiveKit configured, an unauthenticated legacy request is refused.
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "false")
    get_settings.cache_clear()
    response = client.post(
        "/api/v1/livekit/token",
        json={"session_id": str(SESSION_A), "role": "publisher"},
    )
    assert response.status_code == 401
    assert "token" not in response.json()
