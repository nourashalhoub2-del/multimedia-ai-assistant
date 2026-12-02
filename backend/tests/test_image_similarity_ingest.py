"""Task 41 — near-duplicate detection over HTTP ingest (synthetic embedder only).

Uses a test-only ``_ColorAxisEmbedder``: **not** OpenCLIP and **not** proof of real CLIP.
"""

from __future__ import annotations

import io
from collections.abc import Generator
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from app.api.deps import (
    get_frame_ingestion,
    get_frame_ingestion_optional,
    get_memory_store,
    get_question_service,
    get_session_registry,
    get_visual_memory,
    get_visual_memory_optional,
)
from app.config import get_settings
from app.main import create_app
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.questions.question_service import QuestionService
from app.services.vision.decoder import PillowDecoder, frame_quality
from app.services.vision.image_validation import ImageLimits
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.providers import RawDetection, RawOcrLine
from app.services.vlm.grounded_provider import GroundedTemplateProvider


class _ColorAxisEmbedder:
    """Maps mean RGB → 512-d unit vector on one axis (deterministic, test-only)."""

    name = "color-axis-test"
    model_version = "synthetic/v1"

    def embed_rgb(self, rgb: bytes, width: int, height: int) -> list[float]:
        if len(rgb) < 3:
            axis = 0
        else:
            r, g, b = rgb[0], rgb[1], rgb[2]
            axis = (r // 32 + g // 32 + b // 32) % 512
        vec = [0.0] * 512
        vec[axis] = 1.0
        return vec


class FakeDetector:
    name, model_version, labels = "fake-detector", "test", frozenset({"door"})

    def detect(self, image):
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
        self.t = 2000.0

    def __call__(self) -> float:
        return self.t


class AlertRecorder:
    def __init__(self) -> None:
        self.observed = []
        self.door_only = []

    def observe(self, evidence, *, preview_rgb=None):
        self.observed.append(evidence.frame_id)
        return []

    def observe_door(self, evidence, *, preview_rgb=None):
        self.door_only.append(evidence.frame_id)
        return []

    def forget_session(self, session_id):
        return 0


def _png(color: tuple[int, int, int], size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def similarity_client(
    monkeypatch, session_registry, memory_store, fake_clock
) -> Generator[TestClient, None, None]:
    mono = Monotonic()
    embedder = _ColorAxisEmbedder()
    pipeline = VisionPipeline(
        detector=FakeDetector(),
        ocr=FakeOcr(),
        decoder=PillowDecoder(),
        clock=fake_clock,
        quality_fn=frame_quality,
        limits=ImageLimits(max_age=timedelta(seconds=30)),
        embedder=embedder,
    )
    visual_memory = InMemoryVisualMemory()
    alerts = AlertRecorder()
    ingestion = FrameIngestionService(
        registry=session_registry,
        store=memory_store,
        visual_memory=visual_memory,
        runtime=FakeRuntime(pipeline),
        min_interval_ms=100,
        rate_limit_per_minute=60,
        max_concurrent=2,
        retention=timedelta(hours=1),
        clock=fake_clock,
        monotonic=mono,
        embedding_duplicate_max_distance=0.06,
        embedding_dedup_lookback=20,
        alerts=alerts,
    )
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("VLM_PROVIDER", "grounded")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    app.dependency_overrides[get_session_registry] = lambda: session_registry
    app.dependency_overrides[get_frame_ingestion] = lambda: ingestion
    app.dependency_overrides[get_frame_ingestion_optional] = lambda: ingestion
    app.dependency_overrides[get_visual_memory] = lambda: visual_memory
    app.dependency_overrides[get_visual_memory_optional] = lambda: visual_memory
    app.dependency_overrides[get_question_service] = lambda: QuestionService(
        store=memory_store,
        vlm=GroundedTemplateProvider(clock=fake_clock),
        settings=get_settings(),
        visual_memory=visual_memory,
        clock=fake_clock,
    )
    with TestClient(app) as client:
        yield {"client": client, "mono": mono, "alerts": alerts}
    get_settings.cache_clear()


def _start(client: TestClient) -> tuple[str, str]:
    r = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}})
    assert r.status_code == 201
    body = r.json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _send(client, sid, token, data, clock, mono: Monotonic) -> dict:
    mono.t += 2.0
    r = client.post(
        f"/api/v1/sessions/{sid}/frames",
        content=data,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "image/png",
            "X-Captured-At": clock.now.isoformat(),
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_near_duplicate_png_same_color_axis_suppressed(similarity_client, fake_clock) -> None:
    client, mono = similarity_client["client"], similarity_client["mono"]
    sid, token = _start(client)
    base = _png((40, 90, 120))
    first = _send(client, sid, token, base, fake_clock, mono)
    assert first["status"] == "complete" and first["stored"] is True
    near = _png((41, 91, 121))
    dup = _send(client, sid, token, near, fake_clock, mono)
    assert dup["status"] == "duplicate"
    assert dup["stored"] is False
    assert "near_duplicate" in dup["issues"]
    assert dup["frame_id"] == first["frame_id"]
    alerts = similarity_client["alerts"]
    assert [str(frame_id) for frame_id in alerts.observed] == [first["frame_id"]]
    assert len(alerts.door_only) == 1
    assert str(alerts.door_only[0]) == first["frame_id"]  # cite retained observation


@pytest.mark.parametrize("proximity_only", [True, False])
def test_proximity_uses_fresh_boxes_on_semantic_duplicates(similarity_client, fake_clock, proximity_only):
    from app.services.alerts import AlertPolicy, ProactiveAlertService

    client, mono = similarity_client['client'], similarity_client['mono']
    ingestion = client.app.dependency_overrides[get_frame_ingestion]()
    class SizeDetector:
        name, model_version, labels = 'test-size', 'fake', frozenset({'chair'})
        large = False
        def detect(self, image):
            end = 0.9 if self.large else 0.4
            return [RawDetection('chair',0.9,(0.1,0.1,end,end),normalized=True)]
    detector = SizeDetector()
    ingestion._runtime.pipeline().detector = detector
    alerts = ProactiveAlertService(AlertPolicy(proximity_only=proximity_only),clock=fake_clock)
    ingestion._alerts = alerts
    sid, token = _start(client)
    def proximity_events():
        return [event for event in alerts.list_alerts(UUID(sid))[0] if event.alert_type == 'proximity']
    normal = _send(client,sid,token,_png((40,90,120)),fake_clock,mono)
    assert proximity_events() == []
    detector.large = True
    fake_clock.advance(1)
    large = _send(client,sid,token,_png((41,90,120)),fake_clock,mono)
    assert large['status'] == 'duplicate'
    event, = proximity_events()
    assert str(event.frame_id) == normal['frame_id']
    assert event.alert_type == 'proximity'
    observations = client.get(f'/api/v1/sessions/{sid}/observations',headers={'Authorization':f'Bearer {token}'}).json()
    box = observations['observations'][0]['detections'][0]['bbox']
    assert box['x_max'] == 0.9 and box['y_max'] == 0.9
    fake_clock.advance(25)
    _send(client,sid,token,_png((42,90,120)),fake_clock,mono)
    assert len(proximity_events()) == 1


def test_distant_color_stored_as_separate_frame(similarity_client, fake_clock) -> None:
    client, mono = similarity_client["client"], similarity_client["mono"]
    sid, token = _start(client)
    assert _send(client, sid, token, _png((10, 10, 10)), fake_clock, mono)["stored"] is True
    other = _send(client, sid, token, _png((200, 5, 5)), fake_clock, mono)
    assert other["status"] == "complete"
    assert other["stored"] is True


def test_still_live_scene_stays_current_but_stopped_stream_becomes_stale(
    similarity_client, fake_clock
) -> None:
    client, mono = similarity_client["client"], similarity_client["mono"]
    sid, token = _start(client)
    headers = {"Authorization": f"Bearer {token}"}

    first = _send(client, sid, token, _png((40, 90, 120)), fake_clock, mono)
    fake_clock.advance(40)
    duplicate = _send(client, sid, token, _png((41, 91, 121)), fake_clock, mono)
    assert duplicate["status"] == "duplicate"
    assert duplicate["frame_id"] == first["frame_id"]

    current = client.post(
        "/api/v1/questions",
        headers=headers,
        json={"session_id": sid, "question_text": "What is in front of me?", "language": "en"},
    )
    assert current.status_code == 200, current.text
    assert "door" in current.json()["answer_text"]
    assert "I don't have a recent camera view" not in current.json()["answer_text"]

    fake_clock.advance(40)
    stale = client.post(
        "/api/v1/questions",
        headers=headers,
        json={"session_id": sid, "question_text": "What is in front of me?", "language": "en"},
    )
    assert stale.status_code == 200, stale.text
    assert stale.json()["answer_text"].startswith("I don't have a recent camera view")
