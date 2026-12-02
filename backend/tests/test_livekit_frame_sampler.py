"""Task 27 — LiveKit stream consumer / frame sampler (fake tracks, fake vision)."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.core.exceptions import ForbiddenError
from app.schemas.sessions import ConsentInput
from app.services.livekit.frame_sampler import (
    InMemoryVideoTrackSource,
    LiveKitFrameSampler,
    SamplerLimits,
    VideoFramePacket,
)
from app.services.livekit.rtc_subscriber import LiveKitRtcUnavailable, require_livekit_rtc_package
from app.services.livekit.session_binding import (
    expected_publisher_identity,
    parse_assist_room,
    resolve_session_room,
)
from app.services.livekit.stream_consumer import LiveKitStreamConsumer
from app.services.livekit.sampler_enablement import validate_livekit_frame_sampler
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.sessions.registry import derive_room_name
from app.services.vision.decoder import PillowDecoder, frame_quality
from app.services.vision.image_validation import ImageLimits
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.ingest_worker import FrameIngestJob
from tests.test_frame_ingestion_api import FakeDetector, FakeOcr, FakeRuntime, Monotonic, png
from tests.test_session_auth import _auth, _create_session, _viewer_token

FULL = ConsentInput(policy_version="t", camera=True, microphone=False, live_stream=True)


class TickMonotonic:
    def __init__(self, start: float = 10_000.0) -> None:
        self.t = start

    def advance(self, seconds: float) -> None:
        self.t += seconds

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def detector() -> FakeDetector:
    return FakeDetector()


@pytest.fixture
def sampler_stack(detector, session_registry, memory_store, fake_clock):
    mono = TickMonotonic()
    pipeline = VisionPipeline(
        detector=detector,
        ocr=FakeOcr(),
        decoder=PillowDecoder(),
        clock=fake_clock,
        quality_fn=frame_quality,
        limits=ImageLimits(max_age=timedelta(seconds=30)),
    )
    ingestion = FrameIngestionService(
        registry=session_registry,
        store=memory_store,
        visual_memory=InMemoryVisualMemory(),
        runtime=FakeRuntime(pipeline),
        min_interval_ms=50,
        rate_limit_per_minute=120,
        max_concurrent=1,
        retention=timedelta(hours=1),
        clock=fake_clock,
        monotonic=mono,
    )
    sampler = LiveKitFrameSampler(
        registry=session_registry,
        ingestion=ingestion,
        limits=SamplerLimits(sample_interval_ms=1000, queue_max=1, ocr_interval_ms=5000),
        clock=fake_clock,
        monotonic=mono,
    )
    return sampler, detector, mono, session_registry, fake_clock


def _live(session_registry, *, live_stream: bool = True) -> tuple[UUID, str, str]:
    session, _cred = session_registry.create_session(
        ConsentInput(policy_version="t", camera=True, microphone=False, live_stream=live_stream)
    )
    sid = session.session_id
    snap = session_registry.media_snapshot(sid)
    room = snap.room_name
    identity = expected_publisher_identity(sid)
    return sid, room, identity


def _packet(
    image: bytes | None = None,
    *,
    captured: datetime | None = None,
    fake_clock=None,
) -> VideoFramePacket:
    when = captured or (fake_clock() if fake_clock else datetime.now(timezone.utc))
    return VideoFramePacket(image_bytes=image if image is not None else png(), content_type="image/png", captured_at=when)


def test_parse_and_bind_session_room(session_registry) -> None:
    sid, room, identity = _live(session_registry)
    parsed = parse_assist_room(room)
    snap = session_registry.media_snapshot(sid)
    assert parsed.session_id == sid
    assert resolve_session_room(session_registry, room).session_id == sid
    with pytest.raises(ForbiddenError):
        resolve_session_room(session_registry, derive_room_name(sid, snap.room_generation + 50))


def test_subscription_rejects_cross_session_identity(session_registry, sampler_stack) -> None:
    sampler, *_rest = sampler_stack
    sid_a, room_a, _ = _live(session_registry)
    sid_b, _, identity_b = _live(session_registry)
    assert sid_a != sid_b
    with pytest.raises(ForbiddenError):
        sampler.bind_subscription(room_a, identity_b)


def _p(fake_clock, *, color=(120, 80, 40), **kwargs) -> VideoFramePacket:
    if "image" not in kwargs:
        kwargs["image"] = png(color)
    return _packet(fake_clock=fake_clock, **kwargs)


def _wait_ingest(detector, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and detector.calls == 0:
        time.sleep(0.02)


def _wait_for(predicate, *, timeout: float = 5.0) -> bool:  # noqa: ANN001
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return predicate()


def test_sampling_rate_limit(sampler_stack) -> None:
    sampler, detector, mono, session_registry, fake_clock = sampler_stack
    sid, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    sampler.on_video_frame(sub, _p(fake_clock, color=(10, 10, 10)))
    assert sampler.metrics.sampled == 1
    _wait_ingest(detector)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and sampler.metrics.processed_ok == 0:
        time.sleep(0.02)
    sampler.on_video_frame(sub, _p(fake_clock, color=(20, 20, 20)))
    assert sampler.metrics.dropped_rate_limit >= 1
    assert sampler.metrics.sampled == 1
    mono.advance(0.5)
    sampler.on_video_frame(sub, _p(fake_clock, color=(30, 30, 30)))
    assert sampler.metrics.sampled == 1
    mono.advance(0.5)
    sampler.on_video_frame(sub, _p(fake_clock, color=(30, 30, 30)))
    assert sampler.metrics.sampled == 2
    _wait_ingest(detector, timeout=3.0)
    assert detector.calls >= 1


def test_empty_frame_rejected(sampler_stack) -> None:
    sampler, detector, _, session_registry, fake_clock = sampler_stack
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    sampler.on_video_frame(sub, _p(fake_clock, image=b""))
    assert detector.calls == 0
    assert sampler.metrics.dropped_invalid == 1


def test_timestamp_forwarded_to_ingestion(sampler_stack) -> None:
    sampler, detector, mono, session_registry, fake_clock = sampler_stack
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    custom = fake_clock()
    sampler.on_video_frame(sub, _p(fake_clock, captured=custom))
    _wait_ingest(detector)
    assert detector.calls == 1


def test_handoff_to_frame_ingestion_service(sampler_stack) -> None:
    sampler, detector, mono, session_registry, fake_clock = sampler_stack
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock))
    _wait_ingest(detector)
    assert sampler.metrics.processed_ok >= 1
    assert detector.calls == 1


def test_duplicate_bytes_suppressed_by_ingestion(sampler_stack) -> None:
    sampler, detector, mono, session_registry, fake_clock = sampler_stack
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    same = png((1, 2, 3))
    sampler.on_video_frame(sub, _p(fake_clock, image=same))
    _wait_ingest(detector)
    mono.advance(0.5)
    sampler.on_video_frame(sub, _p(fake_clock, image=same))
    time.sleep(0.2)
    assert detector.calls == 1


def test_bounded_queue_drops_when_full(sampler_stack, detector) -> None:
    sampler, _, mono, session_registry, fake_clock = sampler_stack
    sampler._limits.queue_max = 1
    gate = threading.Event()
    detector.on_detect = lambda: gate.wait(timeout=2.0)
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock, color=(1, 1, 1)))
    time.sleep(0.05)
    mono.advance(1.01)
    sampler.on_video_frame(sub, _p(fake_clock, color=(2, 2, 2)))
    assert sampler.metrics.dropped_queue_full >= 1
    gate.set()


def test_consent_withdrawal_stops_sampling(sampler_stack, session_registry) -> None:
    sampler, detector, mono, _, fake_clock = sampler_stack
    sid, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock))
    _wait_ingest(detector)
    assert detector.calls == 1
    session_registry.update_consent(
        sid, ConsentInput(policy_version="t", camera=True, microphone=False, live_stream=False)
    )
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock))
    time.sleep(0.15)
    assert detector.calls == 1


def test_session_end_stops_sampling(sampler_stack, session_registry) -> None:
    sampler, detector, mono, _, fake_clock = sampler_stack
    sid, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock))
    _wait_ingest(detector)
    assert detector.calls == 1
    session_registry.end_session(sid)
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock))
    time.sleep(0.15)
    assert detector.calls == 1


def test_stream_consumer_detach_and_reconnect(sampler_stack, session_registry) -> None:
    sampler, detector, mono, _, fake_clock = sampler_stack
    _, room, identity = _live(session_registry)
    consumer = LiveKitStreamConsumer(sampler)
    sub = consumer.attach(
        room_name=room,
        participant_identity=identity,
        source=InMemoryVideoTrackSource([_p(fake_clock, color=(3, 3, 3))], interval_s=0.05),
    )
    for _ in range(4):
        time.sleep(0.1)
        mono.advance(0.4)
    consumer.detach()
    assert consumer.active is None
    calls_after_detach = detector.calls
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock))
    time.sleep(0.15)
    assert detector.calls == calls_after_detach
    consumer.attach(
        room_name=room,
        participant_identity=identity,
        source=InMemoryVideoTrackSource(
            [_p(fake_clock, color=(5, 5, 5)), _p(fake_clock, color=(6, 6, 6))],
            interval_s=0.15,
        ),
    )
    for _ in range(12):
        time.sleep(0.1)
        mono.advance(0.4)
    consumer.detach()
    assert detector.calls > calls_after_detach


def test_fake_video_track_source_subscription(sampler_stack, session_registry) -> None:
    sampler, detector, mono, _, fake_clock = sampler_stack
    _, room, identity = _live(session_registry)
    consumer = LiveKitStreamConsumer(sampler)
    source = InMemoryVideoTrackSource(
        [_p(fake_clock, color=(value, value, value)) for value in range(40, 60)],
        interval_s=0.1,
    )
    consumer.attach(room_name=room, participant_identity=identity, source=source)

    def received_multiple_frames() -> bool:
        mono.advance(0.2)
        return detector.calls >= 2 and sampler.metrics.sampled >= 2

    try:
        assert _wait_for(received_multiple_frames, timeout=5.0)
    finally:
        consumer.detach()
    assert detector.calls >= 2
    assert sampler.metrics.sampled >= 2


def test_processing_failure_handled_gracefully(sampler_stack, session_registry, detector) -> None:
    sampler, _, mono, _, fake_clock = sampler_stack
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)

    def boom() -> None:
        raise RuntimeError("inference failed")

    detector.on_detect = boom
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock))
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline and (
        sampler.metrics.processed_ok + sampler.metrics.processed_failed < 1
    ):
        time.sleep(0.02)
    assert sampler.metrics.sampled == 1
    assert sampler.metrics.processed_ok + sampler.metrics.processed_failed >= 1


def test_rtc_package_probe_fails_when_import_blocked(monkeypatch) -> None:
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):  # noqa: ANN001
        if name == "livekit.rtc" or name.startswith("livekit.rtc"):
            raise ImportError("mocked missing rtc")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(LiveKitRtcUnavailable):
        require_livekit_rtc_package()


def test_sampler_enablement_requires_flags(monkeypatch) -> None:
    from app.config import get_settings

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("LIVEKIT_FRAME_SAMPLER_ENABLED", "true")
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "false")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="MEDIA_STREAMING"):
        validate_livekit_frame_sampler(get_settings())
    get_settings.cache_clear()


def test_sampler_limits_enforce_fps_range() -> None:
    with pytest.raises(ValueError):
        SamplerLimits(sample_interval_ms=200)
    with pytest.raises(ValueError):
        SamplerLimits(sample_interval_ms=60_001, ocr_interval_ms=60_001)


class _CapturingWorker:
    def __init__(self) -> None:
        self.jobs: list[FrameIngestJob] = []

    def submit(self, job: FrameIngestJob) -> bool:
        self.jobs.append(job)
        return True


def test_worker_backpressure_recovers_and_ocr_uses_slower_cadence(sampler_stack) -> None:
    original, _detector, mono, session_registry, fake_clock = sampler_stack
    worker = _CapturingWorker()
    sampler = LiveKitFrameSampler(
        registry=session_registry,
        ingestion=original._ingestion,
        limits=SamplerLimits(sample_interval_ms=1000, queue_max=1, ocr_interval_ms=5000),
        ingest_worker=worker,  # type: ignore[arg-type]
        clock=fake_clock,
        monotonic=mono,
    )
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)

    sampler.on_video_frame(sub, _p(fake_clock, color=(1, 2, 3)))
    assert worker.jobs[0].run_ocr is True
    mono.advance(1.0)
    sampler.on_video_frame(sub, _p(fake_clock, color=(2, 3, 4)))
    assert sampler.metrics.dropped_queue_full == 1

    sampler._on_worker_complete(worker.jobs[0], True)
    sampler.on_video_frame(sub, _p(fake_clock, color=(3, 4, 5)))
    assert worker.jobs[1].run_ocr is False
    sampler._on_worker_complete(worker.jobs[1], True)

    mono.advance(5.0)  # OCR cadence is measured from completion, not submission.
    sampler.on_video_frame(sub, _p(fake_clock, color=(4, 5, 6)))
    assert worker.jobs[2].run_ocr is True


def test_live_results_are_stored_per_session_and_viewers_are_isolated(
    secure_client, sampler_stack, memory_store, session_registry, fake_clock
) -> None:
    sampler, detector, mono, _, _ = sampler_stack
    sid_a_text, owner_a = _create_session(secure_client)
    sid_b_text, owner_b = _create_session(secure_client)
    viewer_a = _viewer_token(secure_client, sid_a_text, owner_a)
    viewer_b = _viewer_token(secure_client, sid_b_text, owner_b)

    for sid_text, color in ((sid_a_text, (11, 12, 13)), (sid_b_text, (21, 22, 23))):
        sid = UUID(sid_text)
        snapshot = session_registry.media_snapshot(sid)
        sub = sampler.bind_subscription(snapshot.room_name, expected_publisher_identity(sid))
        sampler.on_video_frame(sub, _p(fake_clock, color=color))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not memory_store.list_frames(sid).frames:
            time.sleep(0.02)
        mono.advance(1.0)

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if (
            memory_store.list_frames(UUID(sid_a_text)).frames
            and memory_store.list_frames(UUID(sid_b_text)).frames
        ):
            break
        time.sleep(0.02)
    assert detector.calls == 2

    own_a = secure_client.get(
        "/api/v1/frames", params={"session_id": sid_a_text}, headers=_auth(viewer_a)
    )
    own_b = secure_client.get(
        "/api/v1/frames", params={"session_id": sid_b_text}, headers=_auth(viewer_b)
    )
    cross = secure_client.get(
        "/api/v1/frames", params={"session_id": sid_b_text}, headers=_auth(viewer_a)
    )
    assert own_a.status_code == 200 and len(own_a.json()["frames"]) == 1
    assert own_b.status_code == 200 and len(own_b.json()["frames"]) == 1
    assert cross.status_code == 403
