"""Task 28 — LiveKit token grants for bidirectional data (``operator`` role).

Verifies JWT ``VideoGrants`` via the installed ``livekit-api`` ``TokenVerifier``,
not only that issuance returns HTTP 200.
"""

from __future__ import annotations

import logging

import pytest
from fastapi.testclient import TestClient
from livekit.api import TokenVerifier

from app.config import get_settings
from app.services.livekit.token import _video_grants_for_role, derive_participant_identity
from app.services.sessions.registry import Principal
from uuid import UUID
from datetime import datetime, timedelta, timezone

TEST_API_KEY = "API_test_key_for_pytest_only"
TEST_API_SECRET = "test_secret_must_be_at_least_32_characters_long"
TEST_LIVEKIT_URL = "wss://livekit.test.invalid"

CONSENT = {
    "policy_version": "test-v1",
    "camera": True,
    "microphone": True,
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


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _session(client: TestClient) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": CONSENT}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _viewer(client: TestClient, session_id: str, owner: str) -> str:
    return client.post(
        f"/api/v1/sessions/{session_id}/viewer-grants", headers=_auth(owner)
    ).json()["credential"]["access_token"]


def _verify(token: str):
    return TokenVerifier(TEST_API_KEY, TEST_API_SECRET).verify(token)


def _issue(client, session_id: str, role: str, bearer: str) -> dict:
    return client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": role},
        headers=_auth(bearer),
    )


@pytest.mark.parametrize(
    ("role", "pub", "data", "sub", "sources"),
    [
        ("publisher", True, True, True, ["camera", "microphone"]),
        ("viewer", False, False, True, []),
        ("operator", False, True, True, []),
    ],
)
def test_role_grant_matrix_unit(role, pub, data, sub, sources) -> None:
    grants = _video_grants_for_role(
        role, "assist-room", publish_sources=sources if role == "publisher" else None
    )
    assert grants.can_publish is pub
    assert grants.can_publish_data is data
    assert grants.can_subscribe is sub
    assert list(grants.can_publish_sources or []) == (sources if pub else [])


def test_mobile_publisher_grants_unchanged(secure_client: TestClient, livekit_env: None) -> None:
    session_id, owner = _session(secure_client)
    response = _issue(secure_client, session_id, "publisher", owner)
    assert response.status_code == 200
    claims = _verify(response.json()["token"])
    assert claims.identity == f"mobile-{session_id}"
    assert claims.video is not None
    assert claims.video.can_publish is True
    assert claims.video.can_publish_data is True
    assert claims.video.can_subscribe is True
    assert sorted(claims.video.can_publish_sources) == ["camera", "microphone"]


def test_operator_grants_via_viewer_credential(secure_client: TestClient, livekit_env: None) -> None:
    session_id, owner = _session(secure_client)
    viewer = _viewer(secure_client, session_id, owner)
    response = _issue(secure_client, session_id, "operator", viewer)
    assert response.status_code == 200, response.text
    body = response.json()
    claims = _verify(body["token"])
    assert claims.video is not None
    assert claims.video.room == body["room_name"] == f"assist-{session_id}"
    assert claims.video.can_publish is False
    assert claims.video.can_publish_data is True
    assert claims.video.can_subscribe is True
    assert claims.video.can_publish_sources == []
    assert claims.identity.startswith(f"dashboard-{session_id}-")
    assert not claims.identity.startswith("mobile-")


def test_viewer_role_still_has_no_data_publish(secure_client: TestClient, livekit_env: None) -> None:
    session_id, owner = _session(secure_client)
    viewer = _viewer(secure_client, session_id, owner)
    claims = _verify(_issue(secure_client, session_id, "viewer", viewer).json()["token"])
    assert claims.video is not None
    assert claims.video.can_publish is False
    assert claims.video.can_publish_data is False


def test_owner_cannot_request_operator_or_viewer_roles(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _session(secure_client)
    for role in ("viewer", "operator"):
        response = _issue(secure_client, session_id, role, owner)
        assert response.status_code == 403
        assert response.json()["error"] == "role_not_permitted"


def test_viewer_cannot_request_publisher_role(
    secure_client: TestClient, livekit_env: None
) -> None:
    session_id, owner = _session(secure_client)
    viewer = _viewer(secure_client, session_id, owner)
    assert _issue(secure_client, session_id, "publisher", viewer).status_code == 403


def test_cross_session_operator_token_forbidden(secure_client: TestClient, livekit_env: None) -> None:
    session_a, owner_a = _session(secure_client)
    session_b, _ = _session(secure_client)
    viewer_a = _viewer(secure_client, session_a, owner_a)
    response = _issue(secure_client, session_b, "operator", viewer_a)
    assert response.status_code == 403
    assert response.json()["error"] == "forbidden"


def test_invalid_livekit_role_rejected(secure_client: TestClient, livekit_env: None) -> None:
    session_id, owner = _session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "admin"},
        headers=_auth(owner),
    )
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"


def test_operator_token_ttl_and_room_binding(secure_client: TestClient, livekit_env: None) -> None:
    session_id, owner = _session(secure_client)
    viewer = _viewer(secure_client, session_id, owner)
    response = _issue(secure_client, session_id, "operator", viewer)
    body = response.json()
    claims = _verify(body["token"])
    assert claims.video is not None
    assert claims.video.room == f"assist-{session_id}"
    assert body["expires_at"]
    assert "token" in body and body["token"].count(".") == 2


def test_unconfigured_livekit_does_not_leak_secrets(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "super_secret_livekit_key_never_in_logs_32chars"
    monkeypatch.setenv("LIVEKIT_API_KEY", "k")
    monkeypatch.setenv("LIVEKIT_API_SECRET", secret)
    monkeypatch.setenv("LIVEKIT_URL", "")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    session_id, owner = _session(secure_client)
    with caplog.at_level(logging.DEBUG):
        response = _issue(secure_client, session_id, "publisher", owner)
    assert response.status_code == 503
    assert secret not in response.text
    assert secret not in caplog.text


def test_derive_participant_identity_binds_owner_to_mobile() -> None:
    sid = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")
    cid = UUID("aaaaaaaa-bbbb-4ccc-dddd-eeeeeeeeeeee")
    exp = datetime.now(timezone.utc) + timedelta(hours=1)
    owner = Principal(session_id=sid, role="owner", credential_id=cid, expires_at=exp)
    viewer = Principal(session_id=sid, role="viewer", credential_id=UUID(int=2), expires_at=exp)
    assert derive_participant_identity(owner) == f"mobile-{sid}"
    assert derive_participant_identity(viewer).startswith(f"dashboard-{sid}-")
