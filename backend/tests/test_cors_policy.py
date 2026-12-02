"""CORS hardening: bearer-token API, so no credentialed CORS and no wildcard in production."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app


def _client(monkeypatch: pytest.MonkeyPatch, **env: str) -> TestClient:
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return TestClient(create_app())


def test_allowed_origin_preflight_without_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, CORS_ORIGINS="http://localhost:5173")
    response = client.options(
        "/api/v1/sessions",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-credentials" not in response.headers
    assert "DELETE" not in response.headers["access-control-allow-methods"]
    get_settings.cache_clear()


def test_unknown_origin_gets_no_cors_grant(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch, CORS_ORIGINS="http://localhost:5173")
    response = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers
    get_settings.cache_clear()


def test_wildcard_origin_refused_outside_development() -> None:
    with pytest.raises(ValueError):
        Settings(APP_ENV="production", CORS_ORIGINS="*").cors_origin_list
    assert Settings(APP_ENV="development", CORS_ORIGINS="*").cors_origin_list == ["*"]
