"""Bonus B-01 proactive change alerts (PROPOSED; disabled by default)."""

from __future__ import annotations

import io
import re
from pathlib import Path
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.api.deps import (
    get_alert_service,
    get_frame_ingestion,
    get_frame_ingestion_optional,
    get_memory_store,
    get_session_registry,
)
from app.config import get_settings
from app.main import create_app
from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection, OcrLine
from app.services.alerts import AlertPolicy, DoorPromptScorer, ProactiveAlertService, change_score, frame_signature
from app.services.alerts.service import TEMPLATES
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.vision.decoder import PillowDecoder, frame_quality
from app.services.vision.image_validation import ImageLimits
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.providers import RawDetection, RawOcrLine

BOX = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.5, y_max=0.5)
UNSAFE = re.compile(r"\b(safe|clear path|path is clear|go ahead|turn left|turn right|walk|cross)\b", re.IGNORECASE)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def _frame(session_id: UUID, *, texts=(), labels=(), embedding=None) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=datetime.now(timezone.utc),
        ocr_lines=[OcrLine(text=t, confidence=c, bbox=BOX) for t, c in texts],
        detections=[ObjectDetection(label=lbl, confidence=c, bbox=BOX) for lbl, c in labels],
        clip_embedding=embedding,
        provenance=EvidenceProvenance(
            pipeline_version="t", processed_width=64, processed_height=48,
            detection=AnalysisRun(provider="fake", status="ok"), ocr=AnalysisRun(provider="fake", status="ok"),
        ),
    )


def _rgb(color=(120, 120, 120), *, square=None) -> tuple[bytes, int, int]:
    img = Image.new("RGB", (64, 48), color)
    if square:
        ImageDraw.Draw(img).rectangle(square, fill=(250, 250, 250))
    return img.tobytes(), 64, 48


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def service(clock: Clock) -> ProactiveAlertService:
    return ProactiveAlertService(AlertPolicy(door_min_area=0.25, door_min_height=0.7), clock=clock)


SID = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")


# ----- policy ------------------------------------------------------------------------------


def test_static_scene_produces_zero_alerts(service: ProactiveAlertService, clock: Clock) -> None:
    first = service.observe(_frame(SID, texts=[("EXIT", 0.9)], labels=[("door", 0.9)]), preview_rgb=_rgb())
    assert [alert.message for alert in first] == ["Sign: EXIT", "Door ahead."]
    for _ in range(9):
        alerts = service.observe(_frame(SID, texts=[("EXIT", 0.9)], labels=[("door", 0.9)]), preview_rgb=_rgb())
        assert alerts == []
        clock.advance(2)
    assert len(service.list_alerts(SID)[0]) == 2


def test_first_frame_alerts_for_a_recognised_sign(service: ProactiveAlertService) -> None:
    alerts = service.observe(_frame(SID, texts=[("EXIT", 0.9)], labels=[("door", 0.9)]))
    assert [(alert.alert_type, alert.message) for alert in alerts] == [("sign", "Sign: EXIT"), ("closed_door", "Door ahead.")]
    assert alerts[0].spoken_message == "Text: EXIT"
    assert alerts[0].value == "EXIT"


def test_sign_a_then_sign_b_gives_exactly_one_new_text_alert(service: ProactiveAlertService, clock: Clock) -> None:
    service.observe(_frame(SID, texts=[("EXIT", 0.9)]))
    clock.advance(2)
    frame_b = _frame(SID, texts=[("Platform 3", 0.92)])
    alerts = service.observe(frame_b)
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert.alert_type == "new_text"
    assert alert.message == "New text visible: Platform 3"
    assert alert.frame_id == frame_b.frame_id
    assert alert.session_id == SID
    assert alert.confidence == pytest.approx(0.92)
    assert alert.dedup_key == "new_text:platform 3"
    assert alert.seq == 2
    assert alert.announce is False


def test_repeated_text_is_suppressed(service: ProactiveAlertService, clock: Clock) -> None:
    service.observe(_frame(SID, texts=[("EXIT", 0.9)]))
    clock.advance(1)
    assert len(service.observe(_frame(SID, texts=[("OPEN", 0.9)]))) == 1
    for _ in range(3):  # same text stays in view
        clock.advance(1)
        assert service.observe(_frame(SID, texts=[("OPEN", 0.9)])) == []
    # Flicker: text disappears and returns inside the 20 s cooldown -> still suppressed.
    clock.advance(1)
    service.observe(_frame(SID))
    clock.advance(1)
    assert service.observe(_frame(SID, texts=[("open", 0.9)])) == []  # case-insensitive dedup
    # After the cooldown the same text may alert again.
    clock.advance(25)
    service.observe(_frame(SID))
    clock.advance(1)
    assert [a.message for a in service.observe(_frame(SID, texts=[("OPEN", 0.9)]))] == ["New text visible: OPEN"]


def test_low_confidence_is_phrased_possibly_and_very_low_is_ignored(service: ProactiveAlertService, clock: Clock) -> None:
    service.observe(_frame(SID))
    clock.advance(1)
    alerts = service.observe(_frame(SID, texts=[("PHARMACY", 0.45)], labels=[("bus", 0.2)]))
    assert [a.message for a in alerts] == ["Possibly new text visible: PHARMACY"]
    assert alerts[0].confidence == pytest.approx(0.45)
    assert alerts[0].spoken_message is None
    assert alerts[0].announce is False


def test_new_object_alert(service: ProactiveAlertService, clock: Clock) -> None:
    service.observe(_frame(SID, labels=[("chair", 0.9)]))
    clock.advance(1)
    alerts = service.observe(_frame(SID, labels=[("chair", 0.9), ("dog", 0.8)]))
    assert [a.message for a in alerts] == ["New object in view: dog"]
    assert alerts[0].alert_type == "new_object"
    assert alerts[0].spoken_message == "Dog."
    assert alerts[0].value == "dog"
    assert alerts[0].announce is True


def test_object_spoken_phrases_are_short_and_reflect_confidence(service: ProactiveAlertService, clock: Clock) -> None:
    service.observe(_frame(SID))
    clock.advance(1)
    confident = service.observe(_frame(SID, labels=[("chair", 0.9)]))[0]
    assert confident.message == "New object in view: chair"
    assert confident.spoken_message == "Chair."
    clock.advance(1)
    service.observe(_frame(SID))
    clock.advance(1)
    unsure = service.observe(_frame(SID, labels=[("bench", 0.45)]))[0]
    assert unsure.message == "Possibly a new object in view: bench"
    assert unsure.spoken_message == "Maybe a bench."


def test_wall_speaks_at_forty_percent_and_respects_cooldown(
    service: ProactiveAlertService, clock: Clock
) -> None:
    def wall_frame(area_box: BoundingBox) -> FrameEvidence:
        frame = _frame(SID)
        return frame.model_copy(update={
            "detections": [ObjectDetection(label="wall", confidence=0.9, bbox=area_box)]
        })

    below = BoundingBox(x_min=0.0, y_min=0.0, x_max=0.39, y_max=1.0)
    threshold = BoundingBox(x_min=0.0, y_min=0.0, x_max=0.40, y_max=1.0)
    assert service.observe(wall_frame(below)) == []
    clock.advance(1)
    first = service.observe(wall_frame(threshold))
    assert [(alert.alert_type, alert.message) for alert in first] == [
        ("wall", "Wall close ahead."),
    ]
    clock.advance(19)
    assert service.observe(wall_frame(threshold)) == []
    clock.advance(1)
    assert [alert.alert_type for alert in service.observe(wall_frame(threshold))] == ["wall"]


def test_only_configured_obstacle_objects_are_announced_at_minimum_confidence(clock: Clock) -> None:
    service = ProactiveAlertService(
        AlertPolicy(obstacle_labels=("suitcase",)),
        clock=clock,
    )
    service.observe(_frame(SID))
    clock.advance(1)
    events = service.observe(
        _frame(SID, labels=[("suitcase", 0.59), ("chair", 0.95), ("suitcase", 0.8)])
    )
    by_label = {event.dedup_key: event for event in events}
    assert by_label["new_object:chair"].announce is False
    assert by_label["new_object:suitcase"].announce is True


def test_scene_change_only_when_no_text_or_object_alert(service: ProactiveAlertService, clock: Clock) -> None:
    service.observe(_frame(SID), preview_rgb=_rgb((20, 20, 20)))
    clock.advance(1)
    same = service.observe(_frame(SID), preview_rgb=_rgb((22, 22, 22)))
    assert same == []
    clock.advance(1)
    changed = service.observe(_frame(SID), preview_rgb=_rgb((230, 230, 230), square=(0, 0, 30, 20)))
    assert [a.alert_type for a in changed] == ["scene_change"]
    assert changed[0].message == "The camera view changed."
    assert changed[0].announce is False
    clock.advance(1)
    with_text = service.observe(_frame(SID, texts=[("EXIT", 0.9)]), preview_rgb=_rgb((20, 20, 20)))
    assert [a.alert_type for a in with_text] == ["sign"]
    assert with_text[0].message == "Sign: EXIT"


def test_per_session_switch_and_isolation(service: ProactiveAlertService, clock: Clock) -> None:
    other = uuid4()
    service.set_enabled(SID, False)
    for sid in (SID, other):
        service.observe(_frame(sid, texts=[("EXIT", 0.9)]))
    clock.advance(1)
    assert service.observe(_frame(SID, texts=[("OPEN", 0.9)])) == []
    assert len(service.observe(_frame(other, texts=[("OPEN", 0.9)]))) == 1
    assert service.list_alerts(SID)[0] == []
    assert service.is_enabled(SID) is False and service.is_enabled(other) is True


def test_polling_cursor_and_forget(service: ProactiveAlertService, clock: Clock) -> None:
    service.observe(_frame(SID))
    for text in ("A1", "B2", "C3"):
        clock.advance(1)
        service.observe(_frame(SID, texts=[(text, 0.9)]))
    events, cursor = service.list_alerts(SID, after_seq=0, limit=2)
    assert [e.seq for e in events] == [1, 2] and cursor == 2
    events, cursor = service.list_alerts(SID, after_seq=cursor)
    assert [e.message for e in events] == ["New text visible: C3"] and cursor == 3
    assert service.list_alerts(SID, after_seq=3) == ([], 3)
    assert service.forget_session(SID) == 3
    assert service.list_alerts(SID) == ([], 0)


def test_message_templates_never_use_safety_or_navigation_wording() -> None:
    for template in TEMPLATES.values():
        assert not UNSAFE.search(template.format(value="X")), template


def test_change_score_bounds() -> None:
    a = frame_signature(*_rgb((0, 0, 0)))
    b = frame_signature(*_rgb((255, 255, 255)))
    assert change_score(a, a) == 0.0
    assert 0.9 <= change_score(a, b) <= 1.0
    with pytest.raises(ValueError):
        frame_signature(b"\x00" * 10, 64, 48)


def test_policy_validation() -> None:
    with pytest.raises(ValueError):
        AlertPolicy(min_confidence=0.3, possible_min_confidence=0.5)
    with pytest.raises(ValueError):
        AlertPolicy(scene_change_threshold=0)
    with pytest.raises(ValueError):
        AlertPolicy(cooldown_seconds=19.9)


class PromptEncoder:
    def embed_text(self, text: str) -> list[float]:
        if "closed" in text:
            return [1.0, 0.0, 0.0]
        return [0.0, 1.0, 0.0]


class CloseMarginPromptEncoder:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def embed_text(self, text: str) -> list[float]:
        self.prompts.append(text)
        if "closed" in text:
            return [1.0, 0.0]
        return [0.99, 0.141067]


def test_whole_frame_embedding_never_classifies_an_unboxed_door(clock: Clock) -> None:
    service = ProactiveAlertService(
        AlertPolicy(closed_door_min_probability=0.55, closed_door_min_margin=0.04),
        clock=clock,
        clip_text_encoder=PromptEncoder(),
    )
    closed = [1.0, 0.0, 0.0]
    first = service.observe(_frame(SID, embedding=closed))
    assert first == []
    clock.advance(19)
    assert service.observe(_frame(SID, embedding=closed)) == []
    clock.advance(1)
    assert service.observe(_frame(SID, embedding=closed)) == []


@pytest.mark.parametrize(
    ("confidence", "spoken"),
    [(0.9, "Door ahead."), (0.45, "Door ahead.")],
)
def test_detected_closed_door_spoken_confidence(confidence: float, spoken: str, clock: Clock) -> None:
    service = ProactiveAlertService(AlertPolicy(detector_closed_door_min_confidence=0.3), clock=clock)
    alerts = service.observe(_frame(SID, labels=[("closed door", confidence)]))
    assert len(alerts) == 1
    assert alerts[0].alert_type == "closed_door"
    assert alerts[0].spoken_message == spoken


def test_near_duplicate_door_only_check_respects_cooldown(clock: Clock) -> None:
    service = ProactiveAlertService(AlertPolicy(), clock=clock, clip_text_encoder=PromptEncoder())
    closed = _frame(SID, labels=[("closed door", 0.9)], embedding=[1.0, 0.0, 0.0])

    assert len(service.observe_door(closed)) == 1
    clock.advance(19)
    assert service.observe_door(_frame(SID, labels=[("closed door", 0.9)], embedding=closed.clip_embedding)) == []
    clock.advance(1)
    assert len(service.observe_door(_frame(SID, labels=[("closed door", 0.9)], embedding=closed.clip_embedding))) == 1


def test_clip_closed_door_threshold_one_is_an_off_switch(clock: Clock) -> None:
    service = ProactiveAlertService(
        AlertPolicy(closed_door_min_probability=1.0),
        clock=clock,
        clip_text_encoder=PromptEncoder(),
    )
    closed = _frame(SID, embedding=[1.0, 0.0, 0.0])

    assert service.observe(closed) == []
    assert service.observe_door(closed) == []


def test_door_prompt_scorer_rejects_neutral_embedding() -> None:
    scorer = DoorPromptScorer(PromptEncoder())
    closed = scorer.score([1.0, 0.0, 0.0])
    neutral = scorer.score([0.0, 1.0, 0.0])
    assert closed.probability > 0.9 and closed.margin > 0.9
    assert neutral.probability < 0.1 and neutral.margin < 0


def test_door_prompt_scorer_uses_standard_logit_scale_and_specific_competitors() -> None:
    encoder = CloseMarginPromptEncoder()
    score = DoorPromptScorer(encoder).score([1.0, 0.0])

    assert 0.57 < score.probability < 0.59
    assert score.margin == pytest.approx(0.01, abs=0.001)
    assert encoder.prompts == [
        "a photo of a closed door",
        "a closed interior door directly ahead",
        "an open door",
        "a doorway",
        "a photo of a wall",
        "a hallway",
    ]
    assert all("indoor scene" not in prompt for prompt in encoder.prompts)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("EXIT", "Sign: EXIT"),
        ("NO ENTRY", "Sign: NO ENTRY"),
        ("تحذير", "Sign: تحذير"),
        ("ممنوع الدخول", "Sign: ممنوع الدخول"),
    ],
)
def test_target_signs_are_read_without_advice(text: str, expected: str, clock: Clock) -> None:
    service = ProactiveAlertService(AlertPolicy(), clock=clock)
    alerts = service.observe(_frame(SID, texts=[(text, 0.9)]))
    assert [alert.message for alert in alerts] == [expected]
    assert alerts[0].announce is True


@pytest.mark.parametrize(
    ("text", "confidence"),
    [("EXIT", 0.499), ("EXITSCREEN", 0.95), ("ordinary text", 0.99)],
)
def test_sign_announcement_requires_bounded_keyword_and_specific_confidence(
    text: str, confidence: float, clock: Clock
) -> None:
    service = ProactiveAlertService(AlertPolicy(), clock=clock)
    assert service.observe(_frame(SID, texts=[(text, confidence)])) == []


def test_sign_keywords_are_configurable(clock: Clock) -> None:
    service = ProactiveAlertService(AlertPolicy(sign_terms=("PLATFORM",)), clock=clock)
    event = service.observe(_frame(SID, texts=[("PLATFORM 3", 0.9)]))[0]
    assert event.message == "Sign: PLATFORM"
    assert event.announce is True


# ----- HTTP + ingestion ----------------------------------------------------------------------


class SwitchableOcr:
    name, model_version, languages = "fake-ocr", "test", frozenset({"en"})

    def __init__(self) -> None:
        self.text = "EXIT"

    def read(self, image, languages):
        return [RawOcrLine(self.text, 0.95, (0, 0, 20, 10), language="en")]


class FakeDetector:
    name, model_version, labels = "fake-detector", "test", frozenset({"door"})

    def detect(self, image):
        return [RawDetection("door", 0.9, (0, 0, image.width / 2, image.height))]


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


_frame_counter = iter(range(10_000))


def _png() -> bytes:
    """A slightly different frame each call (identical bytes are deduplicated by ingest)."""
    n = next(_frame_counter)
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 48), (120, 80, 40))
    img.putpixel((n % 64, (n // 64) % 48), (121, 81, 41))
    img.save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def alerts_client(monkeypatch, session_registry, memory_store, fake_clock):
    ocr = SwitchableOcr()
    monotonic = Monotonic()
    alert_service = ProactiveAlertService(AlertPolicy(), clock=fake_clock)
    pipeline = VisionPipeline(
        detector=FakeDetector(), ocr=ocr, decoder=PillowDecoder(), clock=fake_clock,
        quality_fn=frame_quality, limits=ImageLimits(max_age=timedelta(seconds=30)),
    )
    ingestion = FrameIngestionService(
        registry=session_registry, store=memory_store, visual_memory=InMemoryVisualMemory(),
        runtime=FakeRuntime(pipeline), min_interval_ms=1000, rate_limit_per_minute=30,
        max_concurrent=1, retention=timedelta(hours=1), clock=fake_clock, monotonic=monotonic,
        alerts=alert_service,
    )
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_ALERTS_ENABLED", "true")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    app.dependency_overrides[get_session_registry] = lambda: session_registry
    app.dependency_overrides[get_frame_ingestion] = lambda: ingestion
    app.dependency_overrides[get_frame_ingestion_optional] = lambda: ingestion
    app.dependency_overrides[get_alert_service] = lambda: alert_service
    with TestClient(app) as c:
        yield c, ocr, monotonic, fake_clock
    get_settings.cache_clear()


def _start(client: TestClient) -> tuple[str, str]:
    r = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _send(client, sid, token, clock) -> None:
    r = client.post(
        f"/api/v1/sessions/{sid}/frames", content=_png(),
        headers={**_auth(token), "Content-Type": "image/png", "X-Captured-At": clock.now.isoformat()},
    )
    assert r.status_code == 200, r.text
    assert r.json()["stored"] is True, r.json()


def test_routes_are_not_mounted_by_default(secure_client: TestClient) -> None:
    paths = {route.path for route in secure_client.app.routes}
    assert "/api/v1/sessions/{session_id}/alerts" not in paths
    assert "/api/v1/sessions/{session_id}/alerts/preferences" not in paths


def test_ingest_to_poll_end_to_end(alerts_client) -> None:
    client, ocr, monotonic, clock = alerts_client
    sid, token = _start(client)
    _send(client, sid, token, clock)  # baseline: EXIT + door
    monotonic.t += 2
    clock.advance(2)
    ocr.text = "Platform 3"
    _send(client, sid, token, clock)

    r = client.get(f"/api/v1/sessions/{sid}/alerts", headers=_auth(token))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["enabled"] is True
    assert [a["message"] for a in body["alerts"]] == ["Sign: EXIT", "Door ahead.", "New text visible: Platform 3"]
    assert body["next_after_seq"] == 3
    again = client.get(f"/api/v1/sessions/{sid}/alerts", params={"after_seq": 3}, headers=_auth(token)).json()
    assert again["alerts"] == []


def test_cross_session_access_is_forbidden(alerts_client) -> None:
    client, *_ = alerts_client
    sid_a, token_a = _start(client)
    sid_b, token_b = _start(client)
    assert client.get(f"/api/v1/sessions/{sid_b}/alerts", headers=_auth(token_a)).status_code == 403
    assert client.put(
        f"/api/v1/sessions/{sid_b}/alerts/preferences", json={"enabled": False}, headers=_auth(token_a)
    ).status_code == 403
    assert client.get(f"/api/v1/sessions/{sid_b}/alerts").status_code == 401
    assert client.get(f"/api/v1/sessions/{sid_b}/alerts", headers=_auth(token_b)).status_code == 200


def test_viewer_can_poll_but_not_change_preferences(alerts_client) -> None:
    client, *_ = alerts_client
    sid, owner = _start(client)
    viewer = client.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=_auth(owner)).json()["credential"]["access_token"]
    assert client.get(f"/api/v1/sessions/{sid}/alerts", headers=_auth(viewer)).status_code == 200
    assert client.put(
        f"/api/v1/sessions/{sid}/alerts/preferences", json={"enabled": False}, headers=_auth(viewer)
    ).status_code == 403
    r = client.put(f"/api/v1/sessions/{sid}/alerts/preferences", json={"enabled": False}, headers=_auth(owner))
    assert r.status_code == 200 and r.json() == {"enabled": False}
    assert client.get(f"/api/v1/sessions/{sid}/alerts", headers=_auth(owner)).json()["enabled"] is False


def test_session_delete_purges_alerts(alerts_client) -> None:
    client, ocr, monotonic, clock = alerts_client
    sid, token = _start(client)
    _send(client, sid, token, clock)
    monotonic.t += 2
    clock.advance(2)
    ocr.text = "OPEN"
    _send(client, sid, token, clock)
    service = client.app.dependency_overrides[get_alert_service]()
    assert len(service.list_alerts(UUID(sid))[0]) == 3
    assert client.delete(f"/api/v1/sessions/{sid}", headers=_auth(token)).status_code == 200
    assert service.list_alerts(UUID(sid))[0] == []


def test_closed_door_warns_only_when_the_door_is_close(clock: Clock) -> None:
    service = ProactiveAlertService(
        AlertPolicy(detector_closed_door_min_confidence=0.3, door_min_area=0.25, door_min_height=0.7),
        clock=clock,
    )

    def door_frame(box: BoundingBox) -> FrameEvidence:
        return _frame(SID).model_copy(update={
            "detections": [ObjectDetection(label="closed door", confidence=0.8, bbox=box)]
        })

    far = BoundingBox(x_min=0.4, y_min=0.3, x_max=0.6, y_max=0.7)  # small: 8% area, 40% height
    assert service.observe(door_frame(far)) == []
    tall = BoundingBox(x_min=0.4, y_min=0.1, x_max=0.6, y_max=0.9)  # 80% of the height
    assert [a.alert_type for a in service.observe(door_frame(tall))] == ["closed_door"]


def test_door_size_check_can_be_explicitly_disabled(clock: Clock) -> None:
    service = ProactiveAlertService(AlertPolicy(detector_closed_door_min_confidence=0.3, door_min_area=0, door_min_height=0), clock=clock)
    small = BoundingBox(x_min=0.4, y_min=0.4, x_max=0.5, y_max=0.5)
    frame = _frame(SID).model_copy(update={
        "detections": [ObjectDetection(label="closed door", confidence=0.8, bbox=small)]
    })
    assert [a.alert_type for a in service.observe(frame)] == ["closed_door"]


@pytest.mark.parametrize("box,expected", [
    ((0.4, 0.3, 0.6, 0.7), []),
    ((0.4, 0.1, 0.6, 0.9), ["closed_door"]),
    ((0.1, 0.2, 0.8, 0.8), ["closed_door"]),
])
def test_stable_launcher_door_settings(clock, monkeypatch, box, expected):
    """Use the actual committed launcher thresholds, including the CLIP off switch."""
    from app.config import Settings

    launcher = Path(__file__).resolve().parents[2] / "scripts/start-viewsense-postgres.cmd"
    values = dict(re.findall(r'^set "(ALERT_[A-Z_]+)=([^"\r\n]*)"', launcher.read_text(), re.MULTILINE))
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    settings = Settings(_env_file=None)
    assert settings.alert_proximity_only is False
    assert settings.alert_closed_door_min_probability == 1.0
    service = ProactiveAlertService(AlertPolicy(
        proximity_only=settings.alert_proximity_only,
        closed_door_min_probability=settings.alert_closed_door_min_probability,
        door_min_area=settings.alert_door_min_area,
        door_min_height=settings.alert_door_min_height,
    ), clock=clock)
    evidence = _frame(SID).model_copy(update={"captured_at": clock(), "detections": [
        ObjectDetection(label="closed door", confidence=0.9, bbox=BoundingBox(
            x_min=box[0], y_min=box[1], x_max=box[2], y_max=box[3],
        )),
    ]})
    assert [a.alert_type for a in service.observe(evidence)] == expected
    # The near-duplicate path must preserve detector warnings with CLIP disabled.
    service.forget_session(SID)
    assert [a.alert_type for a in service.observe_door(evidence)] == expected


def test_full_warning_mode_keeps_proximity_wall_and_sign(clock):
    service = ProactiveAlertService(AlertPolicy(closed_door_min_probability=1.0), clock=clock)
    evidence = _frame(SID, texts=[("EXIT", 0.95)]).model_copy(update={
        "captured_at": clock(),
        "detections": [ObjectDetection(label=label, confidence=0.9,
            bbox=BoundingBox(x_min=0.1, y_min=0.1, x_max=0.9, y_max=0.9))
            for label in ("chair", "wall")],
    })
    # Round 2 (B4): a "wall" box on a frame whose OCR reads a sign keyword is the
    # paper sign itself, so the wall candidate is suppressed for that frame.
    assert {a.alert_type for a in service.observe(evidence)} == {"proximity", "sign"}
    assert service.observe(evidence) == []
    clock.advance(5)
    wall_only = evidence.model_copy(update={"captured_at": clock(), "ocr_lines": [],
        "detections": [d for d in evidence.detections if d.label == "wall"]})
    assert {a.alert_type for a in service.observe(wall_only)} == {"wall"}
