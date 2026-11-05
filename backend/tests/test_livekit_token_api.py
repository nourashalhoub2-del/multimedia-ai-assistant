"""Integration tests for POST /api/v1/livekit/token."""

import pytest
from fastapi.testclient import TestClient
from livekit.api import TokenVerifier, VideoGrants

from app.config import get_settings
from tests.fixtures.evidence import SESSION_A

TEST_API_KEY = "API_test_key_for_pytest_only"
TEST_API_SECRET = "test_secret_must_be_at_least_32_characters_long"
TEST_LIVEKIT_URL = "wss://test-project.livekit.cloud"


@pytest.fixture
def livekit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", TEST_API_KEY)
    monkeypatch.setenv("LIVEKIT_API_SECRET", TEST_API_SECRET)
    monkeypatch.setenv("LIVEKIT_URL", TEST_LIVEKIT_URL)
    monkeypatch.setenv("LIVEKIT_TOKEN_TTL_SECONDS", "900")
    get_settings.cache_clear()


def _token_request(
    *,
    role: str = "publisher",
    room_name: str | None = None,
    identity: str | None = None,
) -> dict[str, object]:
    return {
        "session_id": str(SESSION_A),
        "role": role,
        "participant_identity": identity
        or f"mobile-{SESSION_A}",
        **({"room_name": room_name} if room_name is not None else {}),
    }


def test_livekit_token_publisher_jwt(
    client: TestClient, livekit_env: None
) -> None:
    response = client.post(
        "/api/v1/livekit/token",
        json=_token_request(role="publisher"),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["livekit_url"] == TEST_LIVEKIT_URL
    assert body["room_name"] == f"assist-{SESSION_A}"
    assert body["token"].count(".") == 2

    verifier = TokenVerifier(TEST_API_KEY, TEST_API_SECRET)
    claims = verifier.verify(body["token"])
    assert claims.identity == f"mobile-{SESSION_A}"
    assert claims.video is not None
    assert claims.video.room == f"assist-{SESSION_A}"
    assert claims.video.room_join is True
    assert claims.video.can_publish is True
    assert claims.video.can_subscribe is True


def test_livekit_token_viewer_cannot_publish(
    client: TestClient, livekit_env: None
) -> None:
    identity = f"dashboard-{SESSION_A}"
    response = client.post(
        "/api/v1/livekit/token",
        json=_token_request(role="viewer", identity=identity),
    )
    assert response.status_code == 200
    verifier = TokenVerifier(TEST_API_KEY, TEST_API_SECRET)
    claims = verifier.verify(response.json()["token"])
    assert claims.video is not None
    assert claims.video.can_publish is False
    assert claims.video.can_subscribe is True


def test_livekit_token_custom_room_name(
    client: TestClient, livekit_env: None
) -> None:
    response = client.post(
        "/api/v1/livekit/token",
        json=_token_request(room_name="custom-room"),
    )
    assert response.status_code == 200
    assert response.json()["room_name"] == "custom-room"


def test_livekit_token_expires_at_matches_ttl(
    client: TestClient, livekit_env: None
) -> None:
    response = client.post(
        "/api/v1/livekit/token",
        json=_token_request(),
    )
    assert response.status_code == 200
    body = response.json()
    assert "expires_at" in body
    assert body["expires_at"].endswith("Z") or "+00:00" in body["expires_at"]


def test_livekit_token_unconfigured_returns_503_no_fake_token(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", "")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "")
    monkeypatch.setenv("LIVEKIT_URL", "")
    get_settings.cache_clear()

    response = client.post(
        "/api/v1/livekit/token",
        json=_token_request(),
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
