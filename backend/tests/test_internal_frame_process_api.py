"""POST /api/v1/frames/process — internal authentication and ingestion (Task 26)."""

from __future__ import annotations

import base64
import logging
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from datetime import timedelta

from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.vision.decoder import PillowDecoder, frame_quality
from app.services.vision.image_validation import ImageLimits
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.pipeline import VisionPipeline
from tests.test_frame_ingestion_api import FakeDetector, FakeOcr, FakeRuntime, Monotonic, png, start

from app.api.deps import (
    get_frame_ingestion,
    get_frame_ingestion_optional,
    get_memory_store,
    get_session_registry,
)
from app.api.internal_auth import INTERNAL_API_KEY_HEADER
from app.config import get_settings
from app.main import create_app
from app.services.vision.ingest_enablement import validate_internal_frame_process

TEST_KEY = "test-internal-key-32chars-minimum!!"


@pytest.fixture
def detector() -> FakeDetector:
    return FakeDetector()


@pytest.fixture
def monotonic() -> Monotonic:
    return Monotonic()


@pytest.fixture
def internal_client(
    monkeypatch,
    session_registry,
    memory_store,
    fake_clock,
    detector,
    monotonic,
) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("INTERNAL_FRAME_PROCESS_ENABLED", "true")
    monkeypatch.setenv("INTERNAL_API_KEY", TEST_KEY)
    monkeypatch.setenv("FRAME_MAX_BYTES", "200000")
    get_settings.cache_clear()
    pipeline = VisionPipeline(
        detector=detector,
        ocr=FakeOcr(),
        decoder=PillowDecoder(),
        clock=fake_clock,
        quality_fn=frame_quality,
        limits=ImageLimits(max_age=timedelta(seconds=30)),
    )
    ing = FrameIngestionService(
        registry=session_registry,
        store=memory_store,
        visual_memory=InMemoryVisualMemory(),
        runtime=FakeRuntime(pipeline),
        min_interval_ms=1000,
        rate_limit_per_minute=5,
        max_concurrent=1,
        retention=timedelta(hours=1),
        clock=fake_clock,
        monotonic=monotonic,
    )
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    app.dependency_overrides[get_session_registry] = lambda: session_registry
    app.dependency_overrides[get_frame_ingestion] = lambda: ing
    app.dependency_overrides[get_frame_ingestion_optional] = lambda: ing
    with TestClient(app) as client:
        yield client
    get_settings.cache_clear()


def _payload(session_id: str, image: bytes | None = None, *, captured_at: str | None = None, **overrides) -> dict:
    body = {
        "session_id": session_id,
        "captured_at": captured_at or "2026-11-05T19:30:12+00:00",
        "image_base64": base64.b64encode(image or png()).decode("ascii"),
        "content_type": "image/png",
    }
    body.update(overrides)
    return body


def post(client: TestClient, body: dict, *, key: str | None = TEST_KEY) -> object:
    headers = {INTERNAL_API_KEY_HEADER: key} if key is not None else {}
    return client.post("/api/v1/frames/process", json=body, headers=headers)


def test_route_absent_without_internal_flag(secure_client) -> None:
    paths = {route.path for route in secure_client.app.routes}
    assert "/api/v1/frames/process" not in paths


def test_startup_requires_internal_api_key(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("INTERNAL_FRAME_PROCESS_ENABLED", "true")
    monkeypatch.setenv("INTERNAL_API_KEY", "short")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="INTERNAL_API_KEY"):
        validate_internal_frame_process(get_settings())
    get_settings.cache_clear()


def test_missing_internal_key_returns_401(internal_client) -> None:
    sid, _ = start(internal_client)
    r = post(internal_client, _payload(sid), key=None)
    assert r.status_code == 401 and r.json()["error"] == "unauthorized"
    assert TEST_KEY not in r.text


def test_invalid_internal_key_returns_401(internal_client) -> None:
    sid, _ = start(internal_client)
    r = post(internal_client, _payload(sid), key="wrong-key-not-the-secret")
    assert r.status_code == 401
    assert TEST_KEY not in r.text


def test_bearer_token_does_not_authorize_internal_route(internal_client) -> None:
    sid, token = start(internal_client)
    r = internal_client.post(
        "/api/v1/frames/process",
        json=_payload(sid),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 401


def test_valid_internal_key_processes_and_persists(internal_client, memory_store, fake_clock) -> None:
    sid, _ = start(internal_client)
    r = post(internal_client, _payload(sid, captured_at=fake_clock.now.isoformat()))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "complete" and body["stored"] is True
    assert body["frame_id"] is not None
    assert body["session_id"] == sid
    assert body["evidence"]["detections"][0]["label"] == "door"
    listed = memory_store.list_frames(__import__("uuid").UUID(sid))
    assert len(listed.frames) == 1


def test_no_camera_consent_returns_403(internal_client, fake_clock) -> None:
    sid, _ = start(internal_client, camera=False)
    r = post(internal_client, _payload(sid, captured_at=fake_clock.now.isoformat()))
    assert r.status_code == 403 and r.json()["error"] == "consent_required"


def test_invalid_session_id_returns_401(internal_client) -> None:
    r = post(internal_client, _payload("7c9e6679-7425-40de-944b-e07fc1f90ae7"))
    assert r.status_code == 401


def test_malformed_base64_returns_422(internal_client, fake_clock) -> None:
    sid, _ = start(internal_client)
    r = post(internal_client, _payload(sid, image_base64="%%%not-base64%%%"))
    assert r.status_code == 422


def test_oversized_frame_returns_413(internal_client, fake_clock) -> None:
    sid, _ = start(internal_client)
    huge = b"x" * 250_000
    r_big = post(
        internal_client,
        _payload(sid, image=huge, captured_at=fake_clock.now.isoformat()),
    )
    assert r_big.status_code == 413


def test_internal_key_not_logged(internal_client, caplog, fake_clock) -> None:
    sid, _ = start(internal_client)
    with caplog.at_level(logging.INFO):
        post(internal_client, _payload(sid, captured_at=fake_clock.now.isoformat()))
    joined = " ".join(rec.getMessage() for rec in caplog.records)
    assert TEST_KEY not in joined
