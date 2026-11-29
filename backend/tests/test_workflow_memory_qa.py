"""End-to-end API workflow: session -> consent -> frames -> memory -> grounded QA -> observations.

Real: HTTP routes, bearer auth, registry, consent transitions, Pillow decoding,
ingestion limits, stores, full-session memory search, grounded answers.
Scripted: the detector (returns the labels each test asks for). This proves the
orchestration, NOT recognition quality.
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

from app.api.deps import (  # noqa: E402
    get_frame_ingestion,
    get_frame_ingestion_optional,
    get_memory_store,
    get_question_service,
    get_session_registry,
    get_visual_memory,
    get_visual_memory_optional,
)
from app.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.memory.visual_memory import InMemoryVisualMemory  # noqa: E402
from app.services.questions.question_service import QuestionService  # noqa: E402
from app.services.vision.decoder import PillowDecoder, frame_quality  # noqa: E402
from app.services.vision.image_validation import ImageLimits  # noqa: E402
from app.services.vision.ingestion import FrameIngestionService  # noqa: E402
from app.services.vision.pipeline import VisionPipeline  # noqa: E402
from app.services.vision.providers import RawDetection  # noqa: E402
from app.services.vlm.grounded_provider import GroundedTemplateProvider  # noqa: E402

LEFT, RIGHT = (0, 0, 10, 20), (54, 0, 64, 20)


class ScriptedDetector:
    name, model_version = "scripted", "test-1"
    labels = frozenset({"chair", "dog", "door", "person"})

    def __init__(self) -> None:
        self.next: list[RawDetection] = []

    def detect(self, image):
        return list(self.next)


class Rt:
    def __init__(self, pipeline):
        self._p = pipeline

    def pipeline(self):
        return self._p

    def status(self):
        return {}


class Mono:
    t = 0.0

    def __call__(self):
        return self.t


@pytest.fixture
def world(monkeypatch, session_registry, memory_store, fake_clock) -> Generator[dict, None, None]:
    detector, mono = ScriptedDetector(), Mono()
    memory = InMemoryVisualMemory(max_frames_per_session=1000)
    pipeline = VisionPipeline(detector=detector, decoder=PillowDecoder(), clock=fake_clock,
                              quality_fn=frame_quality, limits=ImageLimits(max_age=timedelta(seconds=30)))
    ingestion = FrameIngestionService(
        registry=session_registry, store=memory_store, visual_memory=memory, runtime=Rt(pipeline),
        min_interval_ms=100, rate_limit_per_minute=600, max_concurrent=2,
        retention=timedelta(hours=1), clock=fake_clock, monotonic=mono,
    )
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("VLM_PROVIDER", "grounded")
    get_settings.cache_clear()
    app = create_app()
    o = app.dependency_overrides
    o[get_memory_store] = lambda: memory_store
    o[get_session_registry] = lambda: session_registry
    o[get_frame_ingestion] = o[get_frame_ingestion_optional] = lambda: ingestion
    o[get_visual_memory] = o[get_visual_memory_optional] = lambda: memory
    o[get_question_service] = lambda: QuestionService(
        store=memory_store, vlm=GroundedTemplateProvider(clock=fake_clock),
        settings=get_settings(), visual_memory=memory, clock=fake_clock,
    )
    with TestClient(app) as client:
        r = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}})
        body = r.json()
        yield dict(client=client, detector=detector, mono=mono, clock=fake_clock, memory=memory,
                   store=memory_store, sid=body["session"]["session_id"],
                   auth={"Authorization": f"Bearer {body['credential']['access_token']}"})
    get_settings.cache_clear()


_counter = [0]


def frame(w, labels, seconds_later=1.0):
    """Advance time, script the detector, upload one unique frame."""
    w["clock"].advance(seconds_later)
    w["mono"].t += max(1.0, seconds_later)
    w["detector"].next = [RawDetection(label, 0.9, box) for label, box in labels]
    _counter[0] += 1
    buf = io.BytesIO()
    image = Image.new("RGB", (64, 48), (_counter[0] % 255, 40, 90))
    # Sharp synthetic texture: uniform pixels correctly trigger the blur guard
    # and cannot support the reliable-history assertions in this workflow.
    for y in range(0, 48, 8):
        for x in range(0, 64, 8):
            if (x // 8 + y // 8) % 2 == 0:
                image.paste((230, 230, 230), (x, y, x + 8, y + 8))
    image.save(buf, "PNG")
    r = w["client"].post(
        f"/api/v1/sessions/{w['sid']}/frames", content=buf.getvalue(),
        headers={**w["auth"], "Content-Type": "image/png", "X-Captured-At": w["clock"].now.isoformat()},
    )
    assert r.status_code == 200, r.text
    assert r.json()["quality_issues"] == [], r.json()
    return r.json()


def ask(w, question, language="en"):
    r = w["client"].post("/api/v1/questions", headers=w["auth"],
                         json={"session_id": w["sid"], "question_text": question, "language": language})
    assert r.status_code == 200, r.text
    return r.json()


def test_find_uses_sighting_beyond_the_recent_20(world) -> None:
    dog = frame(world, [("dog", RIGHT)])
    for _ in range(25):
        frame(world, [("chair", LEFT)], seconds_later=2)
    answer = ask(world, "Where is the dog?")
    assert answer["answer_text"].startswith("I don't detect a dog in the current view. I last saw one 50 seconds ago")
    assert "on the right" in answer["answer_text"]
    assert dog["frame_id"] in {ref["frame_id"] for ref in answer["evidence_refs"]}
    assert answer["uncertainty"]["reason_code"] == "object_not_in_current_view"


def test_object_specific_history_and_never_invented(world) -> None:
    frame(world, [("door", LEFT)])
    for _ in range(22):
        frame(world, [("chair", LEFT)])
    hist = ask(world, "When did you see the door?")
    assert "door" in hist["answer_text"] and "22 seconds ago" in hist["answer_text"]
    assert "chair" not in hist["answer_text"]
    absent = ask(world, "Is there a person?")
    assert absent["uncertainty"]["reason_code"] == "object_not_detected"
    assert "Yes" not in absent["answer_text"]


def test_count_and_time_window(world) -> None:
    frame(world, [("chair", LEFT), ("chair", LEFT), ("chair", RIGHT)])
    count = ask(world, "How many chairs are there?")
    assert count["answer_text"].startswith("I can see 3 chairs: 2 on the left and 1 on the right")
    ar_reject = world["client"].post(
        "/api/v1/questions",
        json={"session_id": world["sid"], "question_text": "كم عدد الكراسي؟", "language": "ar"},
        headers=world["auth"],
    )
    assert ar_reject.status_code == 422 and ar_reject.json()["error"] == "unsupported_language"
    world["clock"].advance(120)
    frame(world, [("door", LEFT)], seconds_later=1)
    recent = ask(world, "What did you see in the last 30 seconds?")
    assert recent["uncertainty"]["reason_code"] in ("no_history_in_window", "no_history")
    older = ask(world, "What did you see in the last 5 minutes?")
    assert "chair" in older["answer_text"]


def test_observations_api_search_pagination_and_roles(world) -> None:
    c, sid = world["client"], world["sid"]
    for i in range(7):
        frame(world, [("dog" if i == 2 else "chair", LEFT)])
    url = f"/api/v1/sessions/{sid}/observations"
    first = c.get(url, params={"limit": 3}, headers=world["auth"]).json()
    assert len(first["observations"]) == 3 and first["next_cursor"]
    seen = [o["observation_id"] for o in first["observations"]]
    cursor = first["next_cursor"]
    while cursor:
        page = c.get(url, params={"limit": 3, "cursor": cursor}, headers=world["auth"]).json()
        seen += [o["observation_id"] for o in page["observations"]]
        cursor = page["next_cursor"]
    assert len(seen) == len(set(seen)) == 7
    dogs = c.get(url, params={"label": "dog"}, headers=world["auth"]).json()["observations"]
    assert len(dogs) == 1 and dogs[0]["detection"]["provider"] == "scripted"
    assert dogs[0]["detection"]["model_version"] == "test-1"
    assert c.get(url, params={"cursor": "junk"}, headers=world["auth"]).status_code == 422
    asc_cursor = c.get(url, params={"limit": 1, "order": "asc"}, headers=world["auth"]).json()["next_cursor"]
    assert c.get(url, params={"cursor": asc_cursor}, headers=world["auth"]).status_code == 422

    viewer = c.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=world["auth"]).json()["credential"]
    vh = {"Authorization": f"Bearer {viewer['access_token']}"}
    assert c.get(url, headers=vh).status_code == 200
    other = c.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}}).json()
    oh = {"Authorization": f"Bearer {other['credential']['access_token']}"}
    assert c.get(url, headers=oh).status_code == 403
    assert c.get(url).status_code == 401


def test_camera_withdrawal_purges_evidence_but_keeps_history(world) -> None:
    c, sid = world["client"], world["sid"]
    frame(world, [("door", LEFT)])
    ask(world, "What is in front of me?")
    r = c.put(f"/api/v1/sessions/{sid}/consent", headers=world["auth"],
              json={"policy_version": "v1", "camera": False})
    assert r.status_code == 200
    assert world["memory"].query(UUID(sid), __import__("app.services.memory.query", fromlist=["x"]).ObservationQuery()).observations == []
    assert world["store"].list_recent_frame_evidence(UUID(sid)) == []
    history = c.get("/api/v1/history", params={"session_id": sid}, headers=world["auth"]).json()["items"]
    assert len(history) == 1  # Q&A history is not purged (D9)
    after = ask(world, "Where is the door?")
    assert after["uncertainty"]["reason_code"] == "no_evidence"


def test_end_purges_and_blocks_reads(world) -> None:
    c, sid = world["client"], world["sid"]
    frame(world, [("door", LEFT)])
    assert c.post(f"/api/v1/sessions/{sid}/end", headers=world["auth"]).status_code == 200
    assert c.post(f"/api/v1/sessions/{sid}/end", headers=world["auth"]).status_code == 401  # credential revoked
    assert world["store"].list_recent_frame_evidence(UUID(sid)) == []
    assert c.get(f"/api/v1/sessions/{sid}/observations", headers=world["auth"]).status_code == 401
