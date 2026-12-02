"""Task 61 — every session-scoped route rejects another session's credentials.

The route list is discovered from the running app, so a new session-scoped
route that is not added to ``ROUTE_MATRIX`` fails ``test_matrix_covers_every_session_route``.
Each cross-session attempt must return 403 and must not change session B.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from tests.test_session_auth import FULL_CONSENT, _auth, _create_session, _viewer_token

# Routes that are deliberately NOT session-scoped.
PUBLIC_ROUTES = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/capabilities"),
    ("POST", "/api/v1/sessions"),  # creates a new session; no existing session to protect
}
# Routes that take the session id in the query/body instead of the path.
BODY_OR_QUERY_SCOPED = {
    ("POST", "/api/v1/questions"),
    ("GET", "/api/v1/frames"),
    ("GET", "/api/v1/history"),
    ("POST", "/api/v1/livekit/token"),
}


def _kwargs(method: str, path: str, session_id: str) -> dict[str, Any]:
    if path == "/api/v1/questions":
        return {"json": {"session_id": session_id, "question_text": "What is there?", "language": "en"}}
    if path in ("/api/v1/frames", "/api/v1/history"):
        return {"params": {"session_id": session_id}}
    if path == "/api/v1/livekit/token":
        return {"json": {"session_id": session_id, "role": "publisher"}}
    if path.endswith("/semantic-search"):
        return {"json": {"text": "door"}}
    if path.endswith("/consent"):
        return {"json": FULL_CONSENT}
    return {}


ROUTE_MATRIX: list[tuple[str, str]] = sorted(
    BODY_OR_QUERY_SCOPED
    | {
        ("GET", "/api/v1/sessions/{session_id}"),
        ("PUT", "/api/v1/sessions/{session_id}/consent"),
        ("POST", "/api/v1/sessions/{session_id}/viewer-grants"),
        ("POST", "/api/v1/sessions/{session_id}/end"),
        ("DELETE", "/api/v1/sessions/{session_id}"),
        ("GET", "/api/v1/sessions/{session_id}/observations"),
        ("GET", "/api/v1/sessions/{session_id}/observations/{observation_id}/image"),
        ("DELETE", "/api/v1/sessions/{session_id}/observations/{observation_id}/image"),
        ("POST", "/api/v1/sessions/{session_id}/read-text"),
        ("GET", "/api/v1/sessions/{session_id}/appearance"),
        ("POST", "/api/v1/sessions/{session_id}/semantic-search"),
    }
)


def _app_routes(client: TestClient) -> set[tuple[str, str]]:
    found = set()
    for route in client.app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/api/"):
            for method in route.methods - {"HEAD", "OPTIONS"}:
                found.add((method, route.path))
    return found


def test_matrix_covers_every_session_route(secure_client: TestClient) -> None:
    routes = _app_routes(secure_client)
    uncovered = routes - PUBLIC_ROUTES - set(ROUTE_MATRIX)
    assert not uncovered, f"add these session-scoped routes to ROUTE_MATRIX: {sorted(uncovered)}"
    assert set(ROUTE_MATRIX) <= routes, "ROUTE_MATRIX lists a route the app does not serve"


def _request(client: TestClient, method: str, template: str, session_id: str, token: str):
    path = template.replace("{session_id}", session_id).replace("{observation_id}", str(uuid4()))
    return client.request(method, path, headers=_auth(token), **_kwargs(method, template, session_id))


@pytest.mark.parametrize(("method", "template"), ROUTE_MATRIX, ids=[f"{m} {p}" for m, p in ROUTE_MATRIX])
def test_owner_of_other_session_gets_403_and_changes_nothing(
    secure_client: TestClient, method: str, template: str
) -> None:
    _, owner_a = _create_session(secure_client)
    session_b, owner_b = _create_session(secure_client)

    response = _request(secure_client, method, template, session_b, owner_a)
    assert response.status_code == 403, (method, template, response.text)
    assert response.json()["error"] == "forbidden"

    # Session B is untouched: still readable by its owner and still active.
    after = secure_client.get(f"/api/v1/sessions/{session_b}", headers=_auth(owner_b))
    assert after.status_code == 200
    assert after.json()["status"] == "active"


@pytest.mark.parametrize(("method", "template"), ROUTE_MATRIX, ids=[f"{m} {p}" for m, p in ROUTE_MATRIX])
def test_viewer_of_other_session_gets_403(secure_client: TestClient, method: str, template: str) -> None:
    session_a, owner_a = _create_session(secure_client)
    session_b, _ = _create_session(secure_client)
    viewer_a = _viewer_token(secure_client, session_a, owner_a)

    response = _request(secure_client, method, template, session_b, viewer_a)
    assert response.status_code == 403, (method, template, response.text)


@pytest.mark.parametrize(("method", "template"), ROUTE_MATRIX, ids=[f"{m} {p}" for m, p in ROUTE_MATRIX])
def test_missing_credentials_are_rejected(secure_client: TestClient, method: str, template: str) -> None:
    session_b, _ = _create_session(secure_client)
    path = template.replace("{session_id}", session_b).replace("{observation_id}", str(uuid4()))
    response = secure_client.request(method, path, **_kwargs(method, template, session_b))
    assert response.status_code == 401, (method, template, response.text)
