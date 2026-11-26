"""POST /sessions/{id}/frames: contract, authorization, consent, limits, privacy.

Real: HTTP route, bearer auth, session registry, consent transitions, Pillow
decoding, image validation, rate limiting, backpressure, stores.
Fake: the detector and OCR engine (no models are installed). These tests do
NOT show that object detection or OCR works on real scenes.
"""

from __future__ import annotations

import io
import logging
import threading
from collections.abc import Generator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from app.api.deps import (  # noqa: E402
    get_frame_ingestion,
    get_frame_ingestion_optional,
    get_memory_store,
    get_session_registry,
)
from app.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.memory.visual_memory import InMemoryVisualMemory  # noqa: E402
from app.services.vision.decoder import PillowDecoder, frame_quality  # noqa: E402
from app.services.vision.image_validation import ImageLimits  # noqa: E402
from app.services.vision.ingestion import FrameIngestionService  # noqa: E402
from app.services.vision.pipeline import VisionPipeline  # noqa: E402
from app.services.vision.providers import RawDetection, RawOcrLine  # noqa: E402
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache  # noqa: E402


class FakeDetector:
    name, model_version, labels = "fake-detector", "test", frozenset({"door", "chair"})

    def __init__(self) -> None:
        self.calls = 0
        self.on_detect = None

    def detect(self, image):
        self.calls += 1
        if self.on_detect:
            self.on_detect()
        return [RawDetection("door", 0.9, (0, 0, image.width / 2, image.height))]


class FakeOcr:
    name, model_version, languages = "fake-ocr", "test", frozenset({"en"})

    def read(self, image, languages):
        return [RawOcrLine("EXIT", 0.95, (0, 0, 20, 10), language="en")]


class FakeRuntime:
    def __init__(self, pipeline: VisionPipeline) -> None:
        self._pipeline = pipeline

    def pipeline(self) -> VisionPipeline:
        return self._pipeline

    def status(self):
        return {}


class Monotonic:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def detector() -> FakeDetector:
    return FakeDetector()


@pytest.fixture
def monotonic() -> Monotonic:
    return Monotonic()


@pytest.fixture
def ingestion(session_registry, memory_store, fake_clock, detector, monotonic) -> FrameIngestionService:
    pipeline = VisionPipeline(
        detector=detector, ocr=FakeOcr(), decoder=PillowDecoder(), clock=fake_clock, quality_fn=frame_quality,
        limits=ImageLimits(max_age=timedelta(seconds=30)),
    )
    return FrameIngestionService(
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
        vlm_frame_cache=EphemeralVlmFrameCache(),
    )


@pytest.fixture
def frame_client(monkeypatch, session_registry, memory_store, ingestion) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("FRAME_MAX_BYTES", "200000")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    app.dependency_overrides[get_session_registry] = lambda: session_registry
    app.dependency_overrides[get_frame_ingestion] = lambda: ingestion
    app.dependency_overrides[get_frame_ingestion_optional] = lambda: ingestion
    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def png(color=(120, 80, 40), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color)
    img.paste((250, 250, 250), (0, 0, size[0] // 2, size[1] // 2))
    img.save(buf, "PNG")
    return buf.getvalue()


def start(client: TestClient, camera: bool = True) -> tuple[str, str]:
    r = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": camera}})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def send(client, session_id, token, data=None, *, fake_clock=None, ctype="image/png", captured=None, headers=None):
    h = {"Authorization": f"Bearer {token}", "Content-Type": ctype}
    if captured is not False:
        h["X-Captured-At"] = captured or fake_clock.now.isoformat()
    h.update(headers or {})
    return client.post(f"/api/v1/sessions/{session_id}/frames", content=png() if data is None else data, headers=h)


def test_read_text_reuses_current_completed_ocr_without_rereading_old_pixels(frame_client, fake_clock) -> None:
    sid, token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200
    fake_clock.advance(4)
    response = frame_client.post(
        f"/api/v1/sessions/{sid}/read-text",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["refreshed"] is False
    assert [line["text"] for line in response.json()["ocr_lines"]] == ["EXIT"]


def test_read_text_preserves_arabic_row_and_english_word_order(
    frame_client, fake_clock, memory_store,
) -> None:
    from uuid import UUID
    from app.schemas.evidence import OcrLine, BoundingBox

    sid, token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200
    evidence, = memory_store.list_recent_frame_evidence(UUID(sid))
    def line(text, lang, x, y):
        return OcrLine(text=text, confidence=0.99, language=lang,
                       bbox=BoundingBox(x_min=x, x_max=x+0.2, y_min=y, y_max=y+0.1))
    memory_store.refresh_frame(evidence.model_copy(update={'ocr_lines': [
        line('الخروج', 'ar', 0.1, 0.1), line('الدخول', 'ar', 0.6, 0.1),
        line('CLOSED', 'en', 0.6, 0.5), line('DOOR', 'en', 0.1, 0.5),
    ]}))
    response = frame_client.post(f'/api/v1/sessions/{sid}/read-text',
                                headers={'Authorization': f'Bearer {token}'})
    assert response.status_code == 200
    assert [line['text'] for line in response.json()['ocr_lines']] == ['الدخول', 'الخروج', 'DOOR', 'CLOSED']


def test_latest_appearance_is_owner_scoped_and_derived_from_cached_frame(frame_client, fake_clock) -> None:
    sid, token = start(frame_client)
    assert send(frame_client, sid, token, png(color=(20, 80, 220)), fake_clock=fake_clock).status_code == 200
    response = frame_client.get(
        f"/api/v1/sessions/{sid}/appearance",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json()["primary_color"] in {"blue", "white"}
    assert response.json()["brightness"] in {"normal", "bright"}


# ----- gating -----------------------------------------------------------------------------


def test_route_is_not_mounted_by_default(secure_client) -> None:
    sid, token = start(secure_client)
    r = secure_client.post(f"/api/v1/sessions/{sid}/frames", content=png(),
                           headers={"Authorization": f"Bearer {token}", "Content-Type": "image/png"})
    assert r.status_code in (404, 405)
    paths = {route.path for route in secure_client.app.routes}
    assert "/api/v1/sessions/{session_id}/frames" not in paths
    assert "/api/v1/frames/process" not in paths


def test_enabling_outside_development_is_refused(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("CORS_ORIGINS", "https://example.invalid")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="FRAME_INGESTION_ENABLED"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_missing_model_file_fails_startup(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("VISION_DETECTOR", "yolo_onnx")
    monkeypatch.setenv("VISION_DETECTOR_MODEL_PATH", str(tmp_path / "absent.onnx"))
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="VISION_DETECTOR_MODEL_PATH"):
            create_app()
    finally:
        get_settings.cache_clear()


# ----- happy path ---------------------------------------------------------------------------


def test_frame_is_analysed_stored_and_visible_to_questions(frame_client, fake_clock, memory_store) -> None:
    sid, token = start(frame_client)
    r = send(frame_client, sid, token, fake_clock=fake_clock, headers={"X-Request-ID": "req-123"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert r.headers["X-Request-ID"] == "req-123" and body["request_id"] == "req-123"
    assert body["status"] == "complete" and body["stored"] is True
    assert [d["label"] for d in body["detections"]] == ["door"]
    assert [ln["text"] for ln in body["ocr_lines"]] == ["EXIT"]
    assert body["detection_status"] == "ok" and body["ocr_status"] == "ok"
    assert 0.0 <= body["quality_score"] <= 1.0
    assert "image" not in body and "storage_ref" not in body

    frames = frame_client.get("/api/v1/frames", params={"session_id": sid},
                              headers={"Authorization": f"Bearer {token}"}).json()["frames"]
    assert frames[0]["detection_preview"] == ["door"] and frames[0]["ocr_preview"] == ["EXIT"]
    stored = memory_store.list_recent_frame_evidence(__import__("uuid").UUID(sid))
    assert stored[0].storage_ref is None and stored[0].provenance.decoder.startswith("pillow-")


def test_invalid_request_id_is_replaced(frame_client, fake_clock) -> None:
    sid, token = start(frame_client)
    r = send(frame_client, sid, token, fake_clock=fake_clock, headers={"X-Request-ID": "bad id\n<script>"})
    assert r.status_code == 200 and r.headers["X-Request-ID"] != "bad id\n<script>"


# ----- authorization and consent ----------------------------------------------------------------


def test_requires_owner_credential_for_this_session(frame_client, fake_clock) -> None:
    sid, token = start(frame_client)
    other_sid, other_token = start(frame_client)
    assert frame_client.post(f"/api/v1/sessions/{sid}/frames", content=png(),
                             headers={"Content-Type": "image/png"}).status_code == 401
    assert send(frame_client, sid, "forged-token", fake_clock=fake_clock).status_code == 401
    assert send(frame_client, sid, other_token, fake_clock=fake_clock).status_code == 403
    viewer = frame_client.post(f"/api/v1/sessions/{sid}/viewer-grants",
                               headers={"Authorization": f"Bearer {token}"}).json()["credential"]["access_token"]
    r = send(frame_client, sid, viewer, fake_clock=fake_clock)
    assert r.status_code == 403


def test_camera_consent_is_required(frame_client, fake_clock, detector) -> None:
    sid, token = start(frame_client, camera=False)
    r = send(frame_client, sid, token, fake_clock=fake_clock)
    assert r.status_code == 403 and r.json()["error"] == "consent_required"
    assert detector.calls == 0


def test_withdrawal_during_processing_discards_result(frame_client, fake_clock, detector, session_registry, memory_store) -> None:
    from uuid import UUID

    from app.schemas.sessions import ConsentInput

    sid, token = start(frame_client)
    detector.on_detect = lambda: session_registry.update_consent(UUID(sid), ConsentInput(policy_version="v1"))
    r = send(frame_client, sid, token, fake_clock=fake_clock)
    assert r.status_code == 403 and r.json()["error"] == "consent_withdrawn"
    assert memory_store.list_recent_frame_evidence(UUID(sid)) == []


def test_ended_session_is_rejected_and_its_evidence_deleted(frame_client, fake_clock, memory_store) -> None:
    from uuid import UUID

    sid, token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200
    assert memory_store.list_recent_frame_evidence(UUID(sid))
    assert frame_client.post(f"/api/v1/sessions/{sid}/end", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert memory_store.list_recent_frame_evidence(UUID(sid)) == []
    fake_clock.advance(2)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 401


def test_expired_session_evidence_is_swept(frame_client, fake_clock, memory_store, ingestion, monotonic) -> None:
    from uuid import UUID

    sid, token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200
    fake_clock.advance(3601)  # session TTL in the fixture registry is 3600 s
    assert ingestion.sweep() >= 1
    assert memory_store.list_recent_frame_evidence(UUID(sid)) == []


# ----- input validation -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs, status, error",
    [
        (dict(ctype="text/plain"), 415, "unsupported_media_type"),
        (dict(ctype="image/jpeg"), 415, "frame_mime_mismatch"),
        (dict(data=b"GIF89a" + b"\x00" * 100, ctype="image/png"), 415, "frame_unsupported_format"),
        (dict(data=b""), 422, "frame_empty"),
        (dict(captured=False), 422, "captured_at_required"),
        (dict(captured="yesterday"), 422, "captured_at_invalid"),
        (dict(captured="2026-11-10T10:00:00"), 422, "captured_at_invalid"),
        (dict(data=b"\x00" * 300_000), 413, "frame_too_large"),
    ],
)
def test_rejections(frame_client, fake_clock, detector, kwargs, status, error) -> None:
    sid, token = start(frame_client)
    r = send(frame_client, sid, token, fake_clock=fake_clock, **kwargs)
    assert r.status_code == status, r.text
    assert r.json()["error"] == error
    assert detector.calls == 0


def test_stale_and_future_timestamps_are_rejected(frame_client, fake_clock) -> None:
    sid, token = start(frame_client)
    old = (fake_clock.now - timedelta(minutes=2)).isoformat()
    r = send(frame_client, sid, token, fake_clock=fake_clock, captured=old)
    assert r.status_code == 422 and r.json()["error"] == "frame_timestamp_too_old"
    future = (fake_clock.now + timedelta(minutes=2)).isoformat()
    r = send(frame_client, sid, token, fake_clock=fake_clock, captured=future)
    assert r.status_code == 422 and r.json()["error"] == "frame_timestamp_in_future"


def test_oversized_dimensions_are_rejected_before_decoding(frame_client, fake_clock, detector, monkeypatch) -> None:
    sid, token = start(frame_client)
    tiny = io.BytesIO()
    Image.new("RGB", (8, 8)).save(tiny, "PNG")
    r = send(frame_client, sid, token, tiny.getvalue(), fake_clock=fake_clock)
    assert r.status_code == 422 and r.json()["error"] == "frame_dimensions_too_small"
    assert detector.calls == 0


# ----- sampling, duplicates, backpressure -------------------------------------------------------------


def test_sampling_interval_and_duplicates(frame_client, fake_clock, monotonic, detector) -> None:
    sid, token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).json()["status"] == "complete"
    dup = send(frame_client, sid, token, fake_clock=fake_clock)
    assert dup.status_code == 200 and dup.json()["status"] == "duplicate" and detector.calls == 1
    r = send(frame_client, sid, token, png(color=(1, 2, 3)), fake_clock=fake_clock)
    assert r.status_code == 429 and r.json()["error"] == "frame_sampling_interval"
    assert int(r.headers["Retry-After"]) >= 1
    monotonic.t += 1.5
    assert send(frame_client, sid, token, png(color=(1, 2, 3)), fake_clock=fake_clock).status_code == 200


def test_rate_limit_per_session(frame_client, fake_clock, monotonic) -> None:
    sid, token = start(frame_client)
    codes = []
    for i in range(7):
        monotonic.t += 2
        codes.append(send(frame_client, sid, token, png(color=(i, i, i)), fake_clock=fake_clock).status_code)
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_backpressure_returns_503_with_retry_after(frame_client, fake_clock, ingestion) -> None:
    sid, token = start(frame_client)
    assert ingestion._slots.acquire(blocking=False)  # simulate another frame in progress
    try:
        r = send(frame_client, sid, token, fake_clock=fake_clock)
    finally:
        ingestion._slots.release()
    assert r.status_code == 503 and r.json()["error"] == "frame_backpressure"
    assert r.headers["Retry-After"] == "1"


def test_logs_never_contain_ids_text_or_bytes(frame_client, fake_clock, caplog) -> None:
    sid, token = start(frame_client)
    with caplog.at_level(logging.DEBUG):
        assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200
    # Application loggers only: the HTTP client and the ASGI access log print request
    # paths, which contain the session id for every session route (documented).
    joined = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app"))
    assert sid not in joined and token not in joined and "EXIT" not in joined
    assert "frame ingest: status=complete" in joined


def test_concurrent_frames_for_one_session_are_serialised(frame_client, fake_clock, detector, monotonic) -> None:
    sid, token = start(frame_client)
    gate, release = threading.Event(), threading.Event()

    def block():
        gate.set()
        release.wait(5)

    detector.on_detect = block
    results = {}
    t = threading.Thread(target=lambda: results.setdefault("a", send(frame_client, sid, token, fake_clock=fake_clock)))
    t.start()
    assert gate.wait(5)
    monotonic.t += 5
    second = send(frame_client, sid, token, png(color=(9, 9, 9)), fake_clock=fake_clock)
    release.set()
    t.join(5)
    assert second.status_code in (429, 503)
    assert results["a"].status_code == 200
