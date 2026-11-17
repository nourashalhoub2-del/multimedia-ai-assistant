"""B3 prep: publisher/viewer token contract across Flutter, dashboard, and backend.

Uses ``monkeypatch`` for ``MEDIA_STREAMING_ENABLED`` only inside tests — shipped env stays false.
"""

from __future__ import annotations

import re
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from livekit.api import TokenVerifier

from app.config import get_settings
from app.services.livekit.session_binding import expected_publisher_identity
from app.services.livekit.token import livekit_is_configured

CONSENT = {
    "policy_version": "b3-prep",
    "camera": True,
    "microphone": False,
    "live_stream": True,
}


@pytest.fixture
def streaming_on(monkeypatch: pytest.MonkeyPatch):
    settings = get_settings()
    if not livekit_is_configured(settings):
        pytest.skip("Local LIVEKIT_* not configured (root .env)")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _session(client: TestClient) -> tuple[str, str]:
    body = client.post("/api/v1/sessions", json={"consent": CONSENT}).json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_b3_publisher_token_matches_flutter_expectations(
    secure_client: TestClient, streaming_on: None
) -> None:
    settings = get_settings()
    create = secure_client.post("/api/v1/sessions", json={"consent": CONSENT}).json()
    session_id = create["session"]["session_id"]
    owner = create["credential"]["access_token"]
    sid = UUID(session_id)
    assert create["session"]["room_name"] == f"assist-{session_id}"

    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) >= {"token", "room_name", "livekit_url", "expires_at"}
    assert body["room_name"] == f"assist-{session_id}"
    assert body["livekit_url"] == settings.livekit_url.strip()
    assert body["token"].count(".") == 2

    claims = TokenVerifier(settings.livekit_api_key, settings.livekit_api_secret).verify(
        body["token"]
    )
    assert claims.identity == expected_publisher_identity(sid)
    assert claims.video is not None
    assert claims.video.room == f"assist-{session_id}"
    assert claims.video.can_publish is True
    assert claims.video.can_subscribe is True


def test_b3_dashboard_viewer_roles_share_room_and_url(
    secure_client: TestClient, streaming_on: None
) -> None:
    settings = get_settings()
    session_id, owner = _session(secure_client)
    viewer = secure_client.post(
        f"/api/v1/sessions/{session_id}/viewer-grants",
        headers=_auth(owner),
    ).json()["credential"]["access_token"]

    for role in ("viewer", "operator"):
        response = secure_client.post(
            "/api/v1/livekit/token",
            json={"session_id": session_id, "role": role},
            headers=_auth(viewer),
        )
        assert response.status_code == 200, role
        body = response.json()
        assert body["room_name"] == f"assist-{session_id}"
        assert body["livekit_url"] == settings.livekit_url.strip()
        claims = TokenVerifier(settings.livekit_api_key, settings.livekit_api_secret).verify(
            body["token"]
        )
        assert claims.video is not None
        assert claims.video.room == f"assist-{session_id}"
        assert claims.video.can_publish is False
        assert claims.video.can_subscribe is True
        assert claims.identity.startswith(f"dashboard-{session_id}-")
        assert re.fullmatch(
            rf"dashboard-{re.escape(session_id)}-[0-9a-f]{{12}}",
            claims.identity,
        )


def test_b3_media_streaming_still_false_in_process(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Token route returns streaming_disabled when MEDIA_STREAMING_ENABLED is false."""
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "false")
    get_settings.cache_clear()
    assert get_settings().media_streaming_enabled is False
    session_id, owner = _session(secure_client)
    response = secure_client.post(
        "/api/v1/livekit/token",
        json={"session_id": session_id, "role": "publisher"},
        headers=_auth(owner),
    )
    assert response.status_code == 503
    assert response.json()["error"] == "streaming_disabled"