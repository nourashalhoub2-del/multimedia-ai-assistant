"""Capabilities endpoint + the REAL lifespan wiring of frame ingestion.

The end-to-end test uses the real VisionRuntime, real Pillow decoder, real
registry/auth and real stores. No detector runtime is installed, so the honest
result is: decoder ready, detector unavailable, NO evidence produced.
"""

from __future__ import annotations

import importlib.util
import io
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app


@pytest.fixture
def make_client(monkeypatch):
    def _make(**env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        get_settings.cache_clear()
        return TestClient(create_app())

    yield _make
    get_settings.cache_clear()


def test_default_capabilities_promise_nothing(make_client) -> None:
    with make_client(SESSION_AUTH_MODE="enforced") as client:
        body = client.get("/api/v1/capabilities").json()
    assert body["frame_ingestion_enabled"] is False and body["media_streaming_enabled"] is False
    assert body["private_image_storage_enabled"] is False
    assert body["answer_language_certification"]["en"] == "certified"
    assert "not_certified" in body["answer_language_certification"]["ar"]
    assert body["ocr_languages"] == ["en"]
    for key in ("object_detection", "ocr", "image_embeddings", "speech_to_text", "text_to_speech"):
        assert body[key]["state"] == "not_configured"


@pytest.mark.parametrize("enabled,available", [(False, False), (False, True), (True, False), (True, True)])
def test_image_storage_capability_requires_enabled_service(enabled, available) -> None:
    from fastapi import FastAPI, Request
    from app.api.v1.capabilities import get_capabilities

    app = FastAPI()
    if available:
        app.state.private_images = object()
    settings = get_settings().model_copy(update={"private_image_storage_enabled": enabled})
    result = get_capabilities(Request({"type": "http", "app": app}), settings, None, None)
    assert result.private_image_storage_enabled is (enabled and available)


def test_storage_metrics_expose_only_aggregate_worker_counts() -> None:
    from fastapi import FastAPI, Request
    from types import SimpleNamespace
    from app.api.v1.capabilities import get_capabilities

    app = FastAPI()
    app.state.visual_memory_cleanup = SimpleNamespace(metrics=lambda: {"runs": 3, "lock_timeouts": 1})
    app.state.private_images = SimpleNamespace(metrics=lambda: {"consent_or_session_denied": 2})
    result = get_capabilities(Request({"type": "http", "app": app}), get_settings(), None, None)
    assert result.storage_metrics == {
        "cleanup": {"runs": 3, "lock_timeouts": 1},
        "images": {"consent_or_session_denied": 2},
    }


def test_capabilities_reports_both_configured_ocr_languages(make_client) -> None:
    with make_client(
        VISION_OCR_LANGUAGE="en",
        VISION_OCR_SECONDARY_REC_MODEL_DIR="configured-locally",
    ) as client:
        body = client.get("/api/v1/capabilities").json()

    assert body["ocr_languages"] == ["ar", "en"]


def test_capabilities_never_leak_paths(make_client, tmp_path) -> None:
    model = tmp_path / "secret-model-name.onnx"
    model.write_bytes(b"not a real model")
    with make_client(VISION_DETECTOR="yolo_onnx", VISION_DETECTOR_MODEL_PATH=str(model)) as client:
        text = client.get("/api/v1/capabilities").text
    assert "secret-model-name" not in text and str(tmp_path) not in text


@pytest.mark.skipif(importlib.util.find_spec("PIL") is None, reason="Pillow not installed")
def test_real_runtime_reports_missing_detector_and_fabricates_nothing(make_client, tmp_path) -> None:
    from PIL import Image

    model = tmp_path / "dummy.onnx"
    model.write_bytes(b"not a real model")
    env = dict(
        APP_ENV="development",
        SESSION_AUTH_MODE="enforced",
        FRAME_INGESTION_ENABLED="true",
        VISION_DETECTOR="yolo_onnx",
        VISION_DETECTOR_MODEL_PATH=str(model),
    )
    with make_client(**env) as client:
        created = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}}).json()
        sid, token = created["session"]["session_id"], created["credential"]["access_token"]
        buf = io.BytesIO()
        Image.new("RGB", (64, 48), (90, 90, 90)).save(buf, "PNG")
        r = client.post(
            f"/api/v1/sessions/{sid}/frames",
            content=buf.getvalue(),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "image/png",
                "X-Captured-At": datetime.now(timezone.utc).isoformat(),
            },
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "unavailable" and body["stored"] is False
        assert body["detections"] == [] and body["frame_id"] is None
        assert "detector_not_configured" in body["issues"] or "detector_unavailable" in body["issues"]
        caps = client.get("/api/v1/capabilities").json()
        assert caps["decoder"]["state"] == "ready"
        assert caps["object_detection"]["state"] == "unavailable"
        assert caps["object_detection"]["reason"] in (
            "runtime_not_installed",
            "load_failed",
            "model_load_failed",
        )
        frames = client.get("/api/v1/frames", params={"session_id": sid},
                            headers={"Authorization": f"Bearer {token}"}).json()
        assert frames["frames"] == []
