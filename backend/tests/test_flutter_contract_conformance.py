"""Backend conformance with the Flutter owner-session client (read-only mirror).

Each request below reproduces what frontend/mobile_flutter/lib/session/owner_session.dart
sends (method, path relative to VIEWSENSE_API_BASE_URL, headers, JSON body), and
each assertion checks a response field or status that the Dart code relies on.
This does not run Flutter; it pins the backend side of the contract.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_session_rate_limiter, get_session_registry
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import InMemorySessionRegistry
from tests.conftest import FakeClock

# Dart DateTime.parse accepts: date 'T' time [.fraction up to 6 digits] (Z | ±hh[:]mm)
DART_DATETIME = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|[+-]\d{2}:?\d{2})$"
)
JSON = {"Content-Type": "application/json"}  # DartIoJsonHttpTransport: ContentType.json


def flutter_consent(*, camera: bool, microphone: bool, live_stream: bool) -> dict[str, object]:
    """SessionConsent.toJson() in owner_session.dart."""
    return {
        "policy_version": "2026-11-draft",
        "camera": camera,
        "microphone": microphone,
        "live_stream": live_stream,
        "media_persistence": False,
    }


NONE = flutter_consent(camera=False, microphone=False, live_stream=False)


def _create(client: TestClient, consent: dict[str, object]):
    return client.post("/api/v1/sessions", json={"consent": consent}, headers=JSON)


def _bearer(token: str) -> dict[str, str]:
    return {**JSON, "Authorization": f"Bearer {token}"}


def test_create_response_has_every_field_flutter_parses(secure_client: TestClient) -> None:
    response = _create(secure_client, flutter_consent(camera=True, microphone=False, live_stream=False))
    assert response.status_code == 201  # _parseCreate expects exactly 201
    body = response.json()
    assert isinstance(body["session"]["session_id"], str)
    credential = body["credential"]
    assert credential["role"] == "owner"
    assert credential["token_type"] == "bearer"
    assert isinstance(credential["access_token"], str) and credential["access_token"]
    assert DART_DATETIME.match(credential["expires_at"]), credential["expires_at"]


def test_put_consent_with_flutter_body_returns_200(secure_client: TestClient) -> None:
    created = _create(secure_client, flutter_consent(camera=True, microphone=True, live_stream=True)).json()
    sid, token = created["session"]["session_id"], created["credential"]["access_token"]
    response = secure_client.put(f"/api/v1/sessions/{sid}/consent", json=NONE, headers=_bearer(token))
    assert response.status_code == 200  # _requireSuccess default expectedStatus
    assert response.json()["consent"]["camera"] is False


def test_end_with_empty_json_body_returns_200_and_revokes(secure_client: TestClient) -> None:
    created = _create(secure_client, flutter_consent(camera=True, microphone=False, live_stream=False)).json()
    sid, token = created["session"]["session_id"], created["credential"]["access_token"]
    response = secure_client.post(f"/api/v1/sessions/{sid}/end", json={}, headers=_bearer(token))
    assert response.status_code == 200
    again = secure_client.put(f"/api/v1/sessions/{sid}/consent", json=NONE, headers=_bearer(token))
    assert again.status_code == 401
    assert "error" in again.json()


def test_flutter_teardown_sequence(secure_client: TestClient) -> None:
    """_closeOwnerSession: PUT consent none, then POST end."""
    created = _create(secure_client, flutter_consent(camera=True, microphone=False, live_stream=True)).json()
    sid, token = created["session"]["session_id"], created["credential"]["access_token"]
    assert secure_client.put(f"/api/v1/sessions/{sid}/consent", json=NONE, headers=_bearer(token)).status_code == 200
    assert secure_client.post(f"/api/v1/sessions/{sid}/end", json={}, headers=_bearer(token)).status_code == 200


def test_teardown_after_expiry_yields_401_which_flutter_swallows(
    secure_client: TestClient, fake_clock: FakeClock
) -> None:
    created = _create(secure_client, flutter_consent(camera=True, microphone=False, live_stream=False)).json()
    sid, token = created["session"]["session_id"], created["credential"]["access_token"]
    fake_clock.advance(3601)  # conftest registry TTL is 3600 s
    put = secure_client.put(f"/api/v1/sessions/{sid}/consent", json=NONE, headers=_bearer(token))
    assert put.status_code == 401
    assert put.json()["error"] in {"session_expired", "unauthorized"}


def test_base_url_resolution_matches_backend_paths() -> None:
    """Flutter resolves 'sessions', 'sessions/{id}/consent', 'sessions/{id}/end'
    against a base URL that must include '/api/v1/'."""
    from app.main import create_app

    paths = create_app().openapi()["paths"]
    assert "/api/v1/sessions" in paths
    assert "put" in paths["/api/v1/sessions/{session_id}/consent"]
    assert "post" in paths["/api/v1/sessions/{session_id}/end"]


@pytest.mark.parametrize(
    "consent",
    [
        flutter_consent(camera=True, microphone=False, live_stream=False),
        flutter_consent(camera=True, microphone=True, live_stream=True),
        NONE,
    ],
)
def test_every_flutter_consent_combination_is_accepted(
    secure_client: TestClient, consent: dict[str, object]
) -> None:
    assert _create(secure_client, consent).status_code == 201


def test_429_has_integer_retry_after_that_int_tryparse_accepts(
    secure_client: TestClient, fake_clock: FakeClock
) -> None:
    limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60, clock=fake_clock)
    secure_client.app.dependency_overrides[get_session_rate_limiter] = lambda: limiter
    _create(secure_client, NONE)
    blocked = _create(secure_client, NONE)
    assert blocked.status_code == 429
    assert blocked.json()["error"] == "rate_limited"
    assert re.fullmatch(r"\d+", blocked.headers["retry-after"])


def test_503_capacity_error_code_matches_flutter_string(
    secure_client: TestClient, fake_clock: FakeClock
) -> None:
    registry = InMemorySessionRegistry(
        session_ttl_seconds=600,
        viewer_grant_ttl_seconds=60,
        max_viewer_grants=1,
        max_active_sessions=1,
        clock=fake_clock,
    )
    secure_client.app.dependency_overrides[get_session_registry] = lambda: registry
    _create(secure_client, NONE)
    full = _create(secure_client, NONE)
    assert full.status_code == 503
    assert full.json()["error"] == "session_capacity_reached"


def test_preview_start_stop_cycles_hit_rate_limit_after_ten_per_minute(
    secure_client: TestClient,
) -> None:
    """Each Flutter preview start creates a session (default limit 10 per 60 s).

    Documents the UX consequence: the 11th start within a minute from one
    address (or one carrier NAT) gets 429 even though earlier sessions ended.
    """
    for _ in range(10):
        created = _create(secure_client, flutter_consent(camera=True, microphone=False, live_stream=False))
        assert created.status_code == 201
        body = created.json()
        sid, token = body["session"]["session_id"], body["credential"]["access_token"]
        secure_client.put(f"/api/v1/sessions/{sid}/consent", json=NONE, headers=_bearer(token))
        secure_client.post(f"/api/v1/sessions/{sid}/end", json={}, headers=_bearer(token))
    assert _create(secure_client, NONE).status_code == 429


def test_every_error_response_carries_error_field(secure_client: TestClient) -> None:
    created = _create(secure_client, NONE).json()
    sid = created["session"]["session_id"]
    other = _create(secure_client, NONE).json()["credential"]["access_token"]
    for response in (
        secure_client.put(f"/api/v1/sessions/{sid}/consent", json=NONE, headers=JSON),  # 401
        secure_client.put(f"/api/v1/sessions/{sid}/consent", json=NONE, headers=_bearer(other)),  # 403
        _create(secure_client, {"camera": True}),  # 422
    ):
        assert response.status_code in {401, 403, 422}
        assert isinstance(response.json()["error"], str)
