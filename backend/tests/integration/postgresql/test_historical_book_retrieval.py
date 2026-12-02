"""Phase 7C.1: dashboard/Q&A agreement inside the 180-second evidence TTL."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import get_frame_ingestion, get_memory_store, get_question_service, get_session_registry, get_visual_memory
from app.config import Settings, get_settings
from app.main import create_app
from app.schemas.evidence import AnalysisRun, ObjectDetection
from app.schemas.sessions import ConsentInput
from app.services.questions.question_service import QuestionService
from app.services.vision.decoder import PillowDecoder, frame_quality
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.providers import RawDetection
from app.services.vision.pipeline import VisionResult
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.fixtures.evidence import sample_pipeline_evidence
from tests.integration.postgresql.test_visual_retention_integrity import setup_memory, TTL  # noqa: F401

pytestmark = pytest.mark.postgresql
QUESTION = "Did you see a book before?"


@pytest.fixture
def world(setup_memory, monkeypatch):
    registry, store, memory, clock = setup_memory
    clock.now = datetime(2026, 11, 28, 13, 5, 10, tzinfo=timezone.utc)  # 15:05:10 Beirut
    session, credential = registry.create_session(ConsentInput(policy_version="phase7c1", camera=True))
    other, _ = registry.create_session(ConsentInput(policy_version="phase7c1", camera=True))
    start = clock.now
    settings = Settings(_env_file=None, VLM_PROVIDER="grounded", ARABIC_ANSWER_DRAFT_ENABLED=True)
    service = QuestionService(store=store, visual_memory=memory, settings=settings,
                              vlm=GroundedTemplateProvider(clock=clock), clock=clock)
    for key, value in dict(APP_ENV="test", VLM_PROVIDER="grounded", FRAME_INGESTION_ENABLED="true", SESSION_REGISTRY_BACKEND="memory",
                           SESSION_STORE_BACKEND="memory", VISUAL_MEMORY_BACKEND="memory").items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides.update({get_session_registry: lambda: registry, get_memory_store: lambda: store,
                                    get_visual_memory: lambda: memory, get_question_service: lambda: service})

    def seed(offset, label="chair", *, confidence=0.9, quality=None, status="ok", owner=session):
        captured = start + timedelta(seconds=offset)
        ev = sample_pipeline_evidence(frame_id=uuid4(), session_id=owner.session_id, captured_at=captured)
        ev.detections = [ObjectDetection(label=label, confidence=confidence, bbox=ev.detections[0].bbox)]
        ev.provenance.quality_issues = quality or []
        ev.provenance.detection.status = status
        assert memory.record(ev, consent=owner.consent, session_active=True, retention=TTL, now=captured)
        store.add_frame(ev)
        return ev

    with TestClient(app) as client:
        yield SimpleNamespace(client=client, app=app, clock=clock, start=start, session=session, other=other,
            auth={"Authorization": "Bearer " + credential.access_token}, seed=seed,
            registry=registry, store=store, memory=memory, service=service)


def dashboard(w, label="book"):
    response = w.client.get(f"/api/v1/sessions/{w.session.session_id}/observations",
                            params={"label": label}, headers=w.auth)
    assert response.status_code == 200, response.text
    return response.json()["observations"]


def ask(w, question=QUESTION, language="en"):
    response = w.client.post("/api/v1/questions", headers=w.auth,
        json={"session_id": str(w.session.session_id), "question_text": question, "language": language})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("elapsed", [92, 113])
@pytest.mark.parametrize("newer_count", [9, 19, 25])
def test_dashboard_book_survives_newer_unrelated_history(world, elapsed, newer_count):
    w = world
    book = w.seed(0, "book")
    for i in range(newer_count):
        w.seed(10 + i)
    w.clock.now = w.start + timedelta(seconds=elapsed)
    assert [item["observation_id"] for item in dashboard(w)] == [str(book.frame_id)]
    answer = ask(w)
    assert answer["uncertainty"]["reason_code"] == "historical_object_seen"
    assert [ref["frame_id"] for ref in answer["evidence_refs"]] == [str(book.frame_id)]
    assert datetime.fromisoformat(answer["evidence_refs"][0]["captured_at"].replace("Z", "+00:00")) == book.captured_at


def test_reported_uncertain_then_eight_negative_citations_timeline(world):
    w = world
    book = w.seed(0, "book")
    for i in range(9):
        w.seed(10+i, quality=["image_blurry"])
    w.clock.now = w.start + timedelta(seconds=92)
    assert dashboard(w)
    assert ask(w)["uncertainty"]["reason_code"] == "historical_object_seen"
    for i in range(10):
        w.seed(94+i)
    w.clock.now = w.start + timedelta(seconds=113)
    assert dashboard(w)
    answer = ask(w)
    assert answer["uncertainty"]["reason_code"] == "historical_object_seen"
    assert [ref["frame_id"] for ref in answer["evidence_refs"]] == [str(book.frame_id)]
    # The bound is unchanged: no API retrieval or answer can renew the sighting.
    w.clock.now = w.start + timedelta(seconds=180)
    assert dashboard(w) == []
    expired = ask(w)
    assert expired["uncertainty"]["reason_code"] != "historical_object_seen"
    assert str(book.frame_id) not in {ref["frame_id"] for ref in expired["evidence_refs"]}
    assert w.memory.purge_expired(w.clock.now) == 1
    assert w.registry.get_session(w.session.session_id).status == "active"


@pytest.mark.parametrize("confidence,quality,status", [
    (0.69, [], "ok"), (0.2, [], "ok"), (0.9, ["image_blurry"], "ok"), (0.9, [], "failed"),
])
def test_dashboard_visibility_does_not_override_grounding_safeguards(world, confidence, quality, status):
    w = world
    w.seed(0, "book", confidence=confidence, quality=quality, status=status)
    for i in range(19):
        w.seed(10+i)
    w.clock.now = w.start + timedelta(seconds=113)
    assert dashboard(w)
    expected = "historical_object_possible" if confidence >= 0.35 and not quality and status == "ok" else "historical_presence_uncertain"
    assert ask(w)["uncertainty"]["reason_code"] == expected


def test_foreign_session_book_cannot_answer_history(world):
    w = world
    w.seed(0, "book", owner=w.other)
    for i in range(19):
        w.seed(10+i)
    w.clock.now = w.start + timedelta(seconds=113)
    assert dashboard(w) == []
    assert ask(w)["uncertainty"]["reason_code"] != "historical_object_seen"


def test_real_black_png_does_not_erase_book_or_block_historical_answer(world):
    w = world
    book = w.seed(0, "book")
    book.clip_embedding = [1.0] + [0.0] * 511
    book.provenance.embedding = AnalysisRun(provider="synthetic", model_version="v1", status="ok")
    assert w.memory.refresh(book, retention=TTL, now=w.clock.now)
    assert w.store.refresh_frame(book)

    class EmptyDetector:
        name, model_version, labels = "empty-test", "v1", frozenset({"book"})

        def detect(self, image):
            return []

    class CollidingEmbedder:
        name, model_version = "synthetic", "v1"

        def embed_rgb(self, rgb, width, height):
            return [1.0] + [0.0] * 511

    pipeline = VisionPipeline(detector=EmptyDetector(), embedder=CollidingEmbedder(),
        decoder=PillowDecoder(), clock=w.clock, quality_fn=frame_quality)
    ingestion = FrameIngestionService(registry=w.registry, store=w.store, visual_memory=w.memory,
        runtime=SimpleNamespace(pipeline=lambda: pipeline), min_interval_ms=1000,
        rate_limit_per_minute=60, max_concurrent=1, retention=TTL, clock=w.clock)
    w.app.dependency_overrides[get_frame_ingestion] = lambda: ingestion
    w.clock.advance(80)
    data = io.BytesIO()
    Image.new("RGB", (64, 48), "black").save(data, format="PNG")
    response = w.client.post(f"/api/v1/sessions/{w.session.session_id}/frames", content=data.getvalue(),
        headers={**w.auth, "Content-Type": "image/png", "X-Captured-At": w.clock.now.isoformat()})
    assert response.status_code == 200, response.text
    assert "image_too_dark" in response.json()["quality_issues"]
    assert response.json()["stored"] is True
    w.clock.advance(1)
    assert dashboard(w)[0]["observation_id"] == str(book.frame_id)
    answer = ask(w)
    assert answer["uncertainty"]["reason_code"] == "historical_object_seen"
    assert [ref["frame_id"] for ref in answer["evidence_refs"]] == [str(book.frame_id)]


def test_ingestion_continues_with_identical_pixels_after_cleanup(world):
    w = world

    class Detector:
        name, model_version, labels = "test-book", "v1", frozenset({"book"})
        calls = 0

        def detect(self, image):
            self.calls += 1
            return [RawDetection("book", 0.9, (0, 0, 30, 30))]

    detector = Detector()

    class Embedder:
        name, model_version, dimensions = "test-only-axis", "v1", 512

        def embed_rgb(self, rgb, width, height):
            return [1.0] + [0.0] * 511

    pipeline = VisionPipeline(detector=detector, embedder=Embedder(), decoder=PillowDecoder(),
                              clock=w.clock, quality_fn=frame_quality)
    runtime = SimpleNamespace(pipeline=lambda: pipeline, status=lambda: {})
    ingestion = FrameIngestionService(registry=w.registry, store=w.store, visual_memory=w.memory,
        runtime=runtime, min_interval_ms=1000, rate_limit_per_minute=60, max_concurrent=1,
        retention=TTL, clock=w.clock, monotonic=lambda: (w.clock.now-w.start).total_seconds())
    w.app.dependency_overrides[get_frame_ingestion] = lambda: ingestion
    data = io.BytesIO()
    Image.new("RGB", (64, 48), (80, 100, 120)).save(data, format="PNG")

    def upload():
        response = w.client.post(f"/api/v1/sessions/{w.session.session_id}/frames", content=data.getvalue(),
            headers={**w.auth, "Content-Type": "image/png", "X-Captured-At": w.clock.now.isoformat()})
        assert response.status_code == 200, response.text
        assert response.json()["stored"] is True
        return response.json()

    # Route mounting is controlled by the normal feature flag (enabled in fixture below).
    first = upload()
    w.clock.advance(180)
    assert w.memory.purge_expired(w.clock.now) == 1
    assert dashboard(w) == []
    w.clock.advance(1)
    second = upload()
    assert second["frame_id"] != first["frame_id"]
    assert detector.calls == 2
    assert dashboard(w)
    hit, = w.memory.search_similar(w.session.session_id, [1.0] + [0.0] * 511)
    assert str(hit.frame_id) == second["frame_id"]
    assert hit.captured_at == w.clock.now


@pytest.mark.parametrize("quality,status", [
    (["image_too_dark", "image_blurry"], "ok"), ([], "ok"), ([], "failed"),
])
def test_stationary_book_survives_similar_empty_camera_capture(world, quality, status):
    """A similar embedding must not replace reliable history with empty evidence."""
    w = world
    ingestion = FrameIngestionService(registry=w.registry, store=w.store, visual_memory=w.memory,
        runtime=None, min_interval_ms=1000, rate_limit_per_minute=60, max_concurrent=1,
        retention=TTL, clock=w.clock)

    def capture(offset, label, axis, *, issues=None, detection_status="ok"):
        w.clock.now = w.start + timedelta(seconds=offset)
        ev = sample_pipeline_evidence(frame_id=uuid4(), session_id=w.session.session_id, captured_at=w.clock.now)
        ev.detections = [ObjectDetection(label=label, confidence=0.9, bbox=ev.detections[0].bbox)] if label else []
        ev.ocr_lines = []
        ev.provenance.quality_issues = issues or []
        ev.provenance.detection.status = detection_status
        ev.clip_embedding = [0.0] * 512
        ev.clip_embedding[axis] = 1.0
        ev.provenance.embedding = AnalysisRun(provider="synthetic", model_version="v1", status="ok")
        result = VisionResult("complete", ev, quality_issues=tuple(issues or []))
        prior = ingestion._near_duplicate_match(w.session.session_id, result)
        if prior:
            ingestion._refresh_near_duplicate(w.session.session_id, prior, result)
            return prior.frame_id
        assert ingestion._store_if_still_consented(w.session.session_id, result)
        return ev.frame_id

    laptop = capture(0, "laptop", 0)
    book = capture(20, "book", 1)
    for offset in (30, 90, 120):
        assert capture(offset, "book", 1) == book  # genuine stationary-scene refresh
        answer = ask(w, "Did you see a laptop before?")
        assert answer["uncertainty"]["reason_code"] == "historical_object_seen"
        assert answer["evidence_refs"][0]["frame_id"] == str(laptop)
    assert capture(142, "book", 1) == book
    w.clock.now = w.start + timedelta(seconds=180)
    assert dashboard(w, "laptop") == []
    # Worst-case semantic collision: black/empty pixels get the book's embedding.
    empty = capture(181, None, 1, issues=quality, detection_status=status)
    assert capture(222, None, 1, issues=quality, detection_status=status) == empty
    w.clock.now = w.start + timedelta(seconds=223)  # book capture age 81 seconds
    observations = dashboard(w)
    assert len(observations) == 1
    assert empty != book
    answer = ask(w)
    assert answer["uncertainty"]["reason_code"] == "historical_object_seen"
    assert answer["evidence_refs"][0]["frame_id"] == str(book)
    assert datetime.fromisoformat(answer["evidence_refs"][0]["captured_at"].replace("Z", "+00:00")) == w.start + timedelta(seconds=142)
    # Neither queries nor unrelated frames renew the preserved book's retention.
    w.clock.now = w.start + timedelta(seconds=322)
    assert dashboard(w) == []
    assert ask(w)["uncertainty"]["reason_code"] != "historical_object_seen"
