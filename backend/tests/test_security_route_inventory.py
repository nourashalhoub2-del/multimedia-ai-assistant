"""Negative security regression: every mounted route is either explicitly public or
rejects missing / malformed / forged credentials. Runs with ALL optional features
mounted (frame ingestion, voice questions), so a new route cannot slip in
unauthenticated without failing here.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.config import get_settings
from app.api.internal_auth import INTERNAL_API_KEY_HEADER
from app.main import create_app

PUBLIC = {
    ("GET", "/api/v1/health"),
    ("GET", "/api/v1/capabilities"),
    ("POST", "/api/v1/sessions"),  # unauthenticated by design; rate limited + capped
}
INTERNAL_API_KEY_ROUTES = {
    ("POST", "/api/v1/frames/process"),
}
BAD_HEADERS = [
    {},
    {"Authorization": "Basic dXNlcjpwYXNz"},
    {"Authorization": "Bearer "},
    {"Authorization": "Bearer vs_" + "x" * 40},
]


@pytest.fixture
def everything(monkeypatch):
    for key, value in {
        "APP_ENV": "development",
        "SESSION_AUTH_MODE": "enforced",
        "FRAME_INGESTION_ENABLED": "true",
        "INTERNAL_FRAME_PROCESS_ENABLED": "true",
        "INTERNAL_API_KEY": "security-inventory-test-internal-key",
        "VOICE_QUESTIONS_ENABLED": "true",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        yield app, client
    get_settings.cache_clear()


def _routes(app):
    for route in app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/api/"):
            for method in route.methods - {"HEAD", "OPTIONS"}:
                yield method, route.path


def test_inventory_is_known(everything) -> None:
    app, _ = everything
    paths = {p for _, p in _routes(app)}
    assert "/api/v1/frames/process" in paths
    assert "/api/v1/sessions/{session_id}/frames" in paths
    assert "/api/v1/sessions/{session_id}/voice-questions" in paths
    assert "/api/v1/sessions/{session_id}/observations" in paths
    assert "/api/v1/sessions/{session_id}/read-text" in paths
    assert "/api/v1/sessions/{session_id}/appearance" in paths
    assert "/api/v1/sessions/{session_id}/semantic-search" in paths


def test_every_non_public_route_requires_a_valid_credential(everything) -> None:
    app, client = everything
    sid = str(uuid.uuid4())
    checked = 0
    for method, path in _routes(app):
        if (method, path) in PUBLIC:
            continue
        url = path.replace("{session_id}", sid)
        params = {"session_id": sid} if "{session_id}" not in path else None
        body = {"session_id": sid, "role": "viewer", "question_text": "x", "text": "x", "language": "en",
                "policy_version": "v1"} if method in ("POST", "PUT") else None
        if (method, path) in INTERNAL_API_KEY_ROUTES:
            payload = {
                "session_id": sid,
                "captured_at": "2026-11-05T19:30:12+00:00",
                "image_base64": "iVBORw0KGgo=",
            }
            for headers in ({}, {INTERNAL_API_KEY_HEADER: "wrong-internal-credential"}):
                r = client.request(method, path, json=payload, headers=headers)
                assert r.status_code == 401, (method, path, headers, r.status_code)
            continue
        for headers in BAD_HEADERS:
            r = client.request(method, url, params=params, json=body, headers=headers)
            assert r.status_code == 401, (method, path, headers, r.status_code)
            assert "vs_" not in r.text and "Traceback" not in r.text
        checked += 1
    assert checked >= 10


def test_cross_session_and_viewer_write_denials(everything) -> None:
    _, client = everything
    a = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True, "microphone": True}}).json()
    b = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}}).json()
    sid_a = a["session"]["session_id"]
    owner_a = {"Authorization": f"Bearer {a['credential']['access_token']}"}
    owner_b = {"Authorization": f"Bearer {b['credential']['access_token']}"}
    viewer = client.post(f"/api/v1/sessions/{sid_a}/viewer-grants", headers=owner_a).json()["credential"]["access_token"]
    viewer_a = {"Authorization": f"Bearer {viewer}"}
    owner_only = [
        ("PUT", f"/api/v1/sessions/{sid_a}/consent", {"policy_version": "v1"}),
        ("POST", f"/api/v1/sessions/{sid_a}/viewer-grants", None),
        ("POST", f"/api/v1/sessions/{sid_a}/end", None),
        ("POST", "/api/v1/questions", {"session_id": sid_a, "question_text": "hi", "language": "en"}),
    ]
    for method, url, body in owner_only:
        assert client.request(method, url, json=body, headers=viewer_a).status_code == 403, url
        assert client.request(method, url, json=body, headers=owner_b).status_code == 403, url
    for url in (f"/api/v1/sessions/{sid_a}/frames", f"/api/v1/sessions/{sid_a}/voice-questions"):
        assert client.post(url, content=b"x", headers={**viewer_a, "Content-Type": "image/png"}).status_code == 403
        assert client.post(url, content=b"x", headers={**owner_b, "Content-Type": "image/png"}).status_code == 403
    for method, url in (
        ("POST", f"/api/v1/sessions/{sid_a}/read-text"),
        ("GET", f"/api/v1/sessions/{sid_a}/appearance"),
    ):
        assert client.request(method, url, headers=viewer_a).status_code == 403
        assert client.request(method, url, headers=owner_b).status_code == 403
    for url in (f"/api/v1/sessions/{sid_a}", f"/api/v1/sessions/{sid_a}/observations"):
        assert client.get(url, headers=viewer_a).status_code == 200
        assert client.get(url, headers=owner_b).status_code == 403


def test_termination_is_idempotent_for_the_session_and_revokes_everything(everything) -> None:
    _, client = everything
    a = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}}).json()
    sid = a["session"]["session_id"]
    owner = {"Authorization": f"Bearer {a['credential']['access_token']}"}
    viewer = {"Authorization": "Bearer " + client.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=owner).json()["credential"]["access_token"]}
    assert client.post(f"/api/v1/sessions/{sid}/end", headers=owner).json()["status"] == "ended"
    for headers in (owner, viewer):
        assert client.post(f"/api/v1/sessions/{sid}/end", headers=headers).status_code == 401
        assert client.get(f"/api/v1/sessions/{sid}/observations", headers=headers).status_code == 401
        assert client.get("/api/v1/history", params={"session_id": sid}, headers=headers).status_code == 401


def test_unhandled_errors_are_generic_and_logged_redacted(everything, caplog) -> None:
    import logging

    app, _ = everything
    from app.api.deps import get_visual_memory

    class Broken:
        def query(self, *a, **k):
            raise RuntimeError("secret OCR text: PIN 1234")

    with TestClient(app, raise_server_exceptions=False) as client:
        a = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}}).json()
        sid = a["session"]["session_id"]
        app.dependency_overrides[get_visual_memory] = lambda: Broken()
        try:
            with caplog.at_level(logging.ERROR):
                r = client.get(f"/api/v1/sessions/{sid}/observations",
                               headers={"Authorization": f"Bearer {a['credential']['access_token']}"})
        finally:
            app.dependency_overrides.clear()
    assert r.status_code == 500 and r.json()["error"] == "internal_error"
    assert "PIN 1234" not in r.text and "Traceback" not in r.text and "site-packages" not in r.text
    joined = chr(10).join(rec.getMessage() for rec in caplog.records)
    assert "unhandled error: RuntimeError on GET /api/v1/sessions/:id/observations" in joined
    assert "PIN 1234" not in joined and sid not in joined


def test_app_never_runs_in_starlette_debug_mode(monkeypatch) -> None:
    monkeypatch.setenv("APP_DEBUG", "true")
    get_settings.cache_clear()
    try:
        assert create_app().debug is False
    finally:
        get_settings.cache_clear()
