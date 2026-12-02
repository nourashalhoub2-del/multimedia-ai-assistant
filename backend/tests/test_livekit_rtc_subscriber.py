"""Task 27 — LiveKit RTC room subscriber (mocked SDK)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.config import Settings
from app.services.livekit.frame_sampler import InMemoryVideoTrackSource, LiveKitFrameSampler, SamplerLimits, VideoFramePacket
from app.services.livekit.rtc_token import create_sampler_join_token, sampler_participant_identity
from app.services.livekit.rtc_video_track import RtcVideoTrackSource, _frame_event_to_jpeg_packet
from app.services.livekit.room_subscriber import LiveKitRtcCoordinator, LiveKitRoomConnection, PublisherStreamTarget
from app.services.livekit.stream_consumer import LiveKitStreamConsumer
from livekit.api import TokenVerifier


@pytest.fixture
def livekit_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVEKIT_API_KEY", "devkey")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "x" * 32)
    monkeypatch.setenv("LIVEKIT_URL", "ws://192.168.1.119:7880")


@dataclass
class FakeFrameEvent:
    frame: object


class FakeRoom:
    def __init__(self) -> None:
        from livekit import rtc

        self._handlers: dict[str, object] = {}
        self.connection_state = rtc.ConnectionState.CONN_CONNECTED
        self.name = "assist-room"

    def on(self, event: str):
        def decorator(fn):
            self._handlers[event] = fn
            return fn

        return decorator

    async def connect(self, url: str, token: str) -> None:
        from livekit import rtc

        self.connection_state = rtc.ConnectionState.CONN_CONNECTED

    async def disconnect(self) -> None:
        from livekit import rtc

        self.connection_state = rtc.ConnectionState.CONN_DISCONNECTED

    def emit(self, event: str, *args, **kwargs) -> None:
        handler = self._handlers.get(event)
        if handler is not None:
            handler(*args, **kwargs)


def test_sampler_join_token_is_subscribe_only(livekit_env: None) -> None:
    settings = Settings(
        _env_file=None,
        livekit_api_key="devkey",
        livekit_api_secret="x" * 32,
        livekit_url="ws://192.168.1.119:7880",
    )
    sid = "12345678-1234-4234-8234-123456789abc"
    room = f"assist-{sid}"
    token = create_sampler_join_token(settings, room, ttl=timedelta(minutes=5))
    identity = sampler_participant_identity(room)
    claims = TokenVerifier(settings.livekit_api_key, settings.livekit_api_secret).verify(token)
    assert claims.identity == identity
    assert claims.video.room == room
    assert claims.video.room_join is True
    assert claims.video.can_subscribe is True
    assert claims.video.can_publish is False


@pytest.mark.asyncio
async def test_coordinator_schedule_opens_room_task(
    session_registry, memory_store, fake_clock, livekit_env: None
) -> None:
    from app.services.vision.ingestion import FrameIngestionService
    from tests.test_livekit_frame_sampler import _live, FakeDetector, FakeOcr, FakeRuntime, Monotonic
    from app.services.vision.decoder import PillowDecoder
    from app.services.vision.pipeline import VisionPipeline
    from app.services.memory.visual_memory import InMemoryVisualMemory

    pipeline = VisionPipeline(
        detector=FakeDetector(),
        ocr=FakeOcr(),
        decoder=PillowDecoder(),
        clock=fake_clock,
    )
    ingestion = FrameIngestionService(
        registry=session_registry,
        store=memory_store,
        visual_memory=InMemoryVisualMemory(),
        runtime=FakeRuntime(pipeline),
        min_interval_ms=0,
        rate_limit_per_minute=60,
            max_concurrent=1,
            retention=timedelta(hours=1),
            clock=fake_clock,
            monotonic=Monotonic(),
        )
    sampler = LiveKitFrameSampler(
        registry=session_registry,
        ingestion=ingestion,
        limits=SamplerLimits(),
    )
    consumer = LiveKitStreamConsumer(sampler)
    from app.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    loop = asyncio.get_running_loop()

    class StubConnection(LiveKitRoomConnection):
        connect_calls = 0

        async def connect(self) -> None:
            type(self).connect_calls += 1
            self._room = FakeRoom()

        async def shutdown(self) -> None:
            self._room = None

    coordinator = LiveKitRtcCoordinator(
        settings=settings,
        registry=session_registry,
        consumer=consumer,
        loop=loop,
        room_factory=lambda: FakeRoom(),
        connection_factory=StubConnection,
    )
    await coordinator.start()
    sid, room, identity = _live(session_registry)
    coordinator.schedule_publisher(room_name=room, publisher_identity=identity)
    await asyncio.sleep(0.05)
    assert StubConnection.connect_calls >= 1
    await coordinator.stop()


@pytest.mark.asyncio
async def test_room_connection_attaches_mobile_video_track(
    session_registry, memory_store, fake_clock, livekit_env: None
) -> None:
    from tests.test_livekit_frame_sampler import _live, FakeDetector, FakeOcr, FakeRuntime, Monotonic
    from app.services.vision.ingestion import FrameIngestionService
    from app.services.vision.decoder import PillowDecoder
    from app.services.vision.pipeline import VisionPipeline
    from app.services.memory.visual_memory import InMemoryVisualMemory

    pipeline = VisionPipeline(detector=FakeDetector(), ocr=FakeOcr(), decoder=PillowDecoder(), clock=fake_clock)
    ingestion = FrameIngestionService(
        registry=session_registry,
        store=memory_store,
        visual_memory=InMemoryVisualMemory(),
        runtime=FakeRuntime(pipeline),
        min_interval_ms=0,
        rate_limit_per_minute=60,
        max_concurrent=1,
        retention=timedelta(hours=1),
        clock=fake_clock,
        monotonic=Monotonic(),
    )
    sampler = LiveKitFrameSampler(registry=session_registry, ingestion=ingestion, limits=SamplerLimits())
    consumer = LiveKitStreamConsumer(sampler)
    _, room, identity = _live(session_registry)
    from app.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    fake_room = FakeRoom()
    captured: list[str] = []

    class StubSource:
        def start(self, sink) -> None:  # noqa: ANN001
            captured.append("started")

        def stop(self) -> None:
            captured.append("stopped")

    connection = LiveKitRoomConnection(
        settings=settings,
        registry=session_registry,
        consumer=consumer,
        target=PublisherStreamTarget(room_name=room, publisher_identity=identity),
        loop=asyncio.get_running_loop(),
        room_factory=lambda: fake_room,
        video_track_source_factory=lambda _track: StubSource(),
    )
    await connection.connect()
    track = MagicMock()
    track.kind = 1  # KIND_VIDEO in rtc; patch in handler via KIND_VIDEO constant
    from livekit import rtc

    track.kind = rtc.TrackKind.KIND_VIDEO
    publication = MagicMock()
    participant = MagicMock()
    participant.identity = identity
    fake_room.emit("track_subscribed", track, publication, participant)
    await asyncio.sleep(0.02)
    assert captured == ["started"]
    assert consumer.active is not None
    await connection.shutdown()


def test_frame_event_to_jpeg_packet_minimal() -> None:
    from livekit import rtc

    class StubFrame:
        type = rtc.VideoBufferType.RGB24
        width = 2
        height = 2
        data = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255, 0, 128, 128] * 1)

        def convert(self, fmt):  # noqa: ANN001
            return self

    packet = _frame_event_to_jpeg_packet(FakeFrameEvent(frame=StubFrame()))
    assert packet is not None
    assert packet.content_type == "image/jpeg"
    assert packet.image_bytes.startswith(b"\xff\xd8")


@pytest.mark.asyncio
async def test_rtc_video_track_pushes_packets_to_sink() -> None:
    from livekit import rtc

    loop = asyncio.get_running_loop()
    delivered: list[VideoFramePacket] = []

    class StubFrame:
        type = rtc.VideoBufferType.RGB24
        width = 2
        height = 2
        data = bytes([10] * 12)

        def convert(self, fmt):  # noqa: ANN001
            return self

    class FakeStream:
        def __init__(self) -> None:
            self._sent = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._sent:
                raise StopAsyncIteration
            self._sent = True
            return FakeFrameEvent(frame=StubFrame())

        async def aclose(self) -> None:
            return None

    source = RtcVideoTrackSource(
        track=MagicMock(), loop=loop, video_stream_factory=lambda _t, _l: FakeStream()
    )
    source.start(delivered.append)
    await asyncio.sleep(0.2)
    source.stop()
    assert len(delivered) >= 1

@pytest.mark.asyncio
async def test_rtc_video_track_throttles_encoding_to_newest_frames() -> None:
    """24 fps in, ~2 fps encoded: frames in between are drained without JPEG encoding."""
    from livekit import rtc

    loop = asyncio.get_running_loop()
    delivered: list[VideoFramePacket] = []
    ticks = iter([i * 0.1 for i in range(100)])

    class StubFrame:
        type = rtc.VideoBufferType.RGB24
        width = 2
        height = 2
        data = bytes([10] * 12)

        def convert(self, fmt):  # noqa: ANN001
            return self

    class TenFrameStream:
        def __init__(self) -> None:
            self._left = 10

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._left == 0:
                raise StopAsyncIteration
            self._left -= 1
            return FakeFrameEvent(frame=StubFrame())

        async def aclose(self) -> None:
            return None

    source = RtcVideoTrackSource(
        track=MagicMock(),
        loop=loop,
        video_stream_factory=lambda _t, _l: TenFrameStream(),
        min_emit_interval_s=0.5,
        clock=lambda: next(ticks),
    )
    source.start(delivered.append)
    await asyncio.sleep(0.2)
    source.stop()
    # clock 0.0 .. 0.9 -> emitted at 0.0 and 0.5 only
    assert 1 <= len(delivered) <= 2  # sampled waiting events can be replaced before encoding


def test_rtc_video_track_rejects_negative_interval() -> None:
    with pytest.raises(ValueError):
        RtcVideoTrackSource(track=MagicMock(), loop=MagicMock(), min_emit_interval_s=-1)


@pytest.mark.asyncio
async def test_slow_jpeg_encoding_keeps_delivery_loop_and_latest_queue_responsive(monkeypatch):
    import time
    from app.services.livekit import rtc_video_track as module

    queue = asyncio.Queue(maxsize=1)
    delivered, encoded = [], []
    total = 30

    class Stream:
        def __aiter__(self):
            return self
        async def __anext__(self):
            item = await queue.get()
            if item is None:
                raise StopAsyncIteration
            return item
        async def aclose(self):
            pass

    def encode(index, *, captured_at):
        encoded.append(index)
        time.sleep(0.03)  # scripted CPU/encoder latency; no camera media
        return VideoFramePacket(str(index).encode(), "image/jpeg", captured_at)

    monkeypatch.setattr(module, "_frame_event_to_jpeg_packet", encode)
    async def produce():
        for index in range(total):
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(index)
            await asyncio.sleep(0)  # burst without Windows timer-resolution dependence
        await queue.put(None)

    source = RtcVideoTrackSource(track=MagicMock(), loop=asyncio.get_running_loop(),
                                video_stream_factory=lambda *_: Stream(), min_emit_interval_s=0)
    source._sink = delivered.append
    await asyncio.wait_for(asyncio.gather(source._pump_frames(), produce()), timeout=3)
    assert len(encoded) < total // 2
    assert delivered[-1].image_bytes == str(total - 1).encode()
    metrics = source.metrics()
    assert metrics["received"] == total
    assert metrics["replaced_encode_waiting"] > 0
    assert metrics["emitted"] == len(delivered)
    assert metrics["pump_errors"] == 0
    print(f"Controlled encoder: {total} arrivals, {len(encoded)} encoded, latest delivered={total - 1}")


@pytest.mark.asyncio
async def test_live_stream_does_not_request_rgb_conversion_for_every_frame(monkeypatch):
    from livekit import rtc
    captured = []
    class EmptyStream:
        def __aiter__(self):
            return self
        async def __anext__(self):
            raise StopAsyncIteration
        async def aclose(self):
            pass
    def factory(**kwargs):
        captured.append(kwargs)
        return EmptyStream()
    monkeypatch.setattr(rtc.VideoStream, "from_track", factory)
    source = RtcVideoTrackSource(track=MagicMock(), loop=asyncio.get_running_loop())
    source._sink = lambda _: None
    await source._pump_frames()
    assert captured[0]["capacity"] == 1
    assert "format" not in captured[0]
