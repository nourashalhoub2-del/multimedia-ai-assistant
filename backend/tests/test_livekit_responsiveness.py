"""Scripted ownership waits and delivery failures; no camera/model inputs."""
import asyncio
import logging
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.schemas.sessions import ConsentInput
from app.services.livekit.frame_sampler import LiveKitFrameSampler, SamplerLimits, VideoFramePacket
from app.services.livekit.rtc_video_track import RtcVideoTrackSource
from app.services.livekit.session_binding import expected_publisher_identity


@pytest.mark.asyncio
@pytest.mark.parametrize("revoke", [False, True])
async def test_db_wait_does_not_block_loop_and_worker_submission_stays_on_loop(session_registry, fake_clock, monkeypatch, revoke):
    owner_thread = threading.get_ident()
    jobs = []

    def submit(job):
        assert threading.get_ident() == owner_thread
        jobs.append(job)
        return True

    worker = SimpleNamespace(submit=submit, submit_live=submit, submit_preview=lambda job: None)
    sampler = LiveKitFrameSampler(registry=session_registry,
        ingestion=SimpleNamespace(wants_ocr=lambda sid: False), limits=SamplerLimits(),
        ingest_worker=worker, monotonic=lambda: 100.)
    session, _ = session_registry.create_session(ConsentInput(
        policy_version="test", camera=True, microphone=False, live_stream=True))
    subscription = sampler.bind_subscription(session.room_name, expected_publisher_identity(session.session_id))
    entered, release = threading.Event(), threading.Event()
    original = session_registry.media_snapshot

    def slow_snapshot(sid):
        entered.set()
        assert release.wait(2)
        return original(sid)

    monkeypatch.setattr(session_registry, "media_snapshot", slow_snapshot)
    packet = VideoFramePacket(b"generated fixture" * 2, "image/jpeg", fake_clock())
    task = asyncio.create_task(sampler.on_video_frame_async(subscription, packet))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        # This coroutine represents unrelated HTTP/signalling on the same loop.
        heartbeat = asyncio.Event()
        asyncio.get_running_loop().call_soon(heartbeat.set)
        await asyncio.wait_for(heartbeat.wait(), .2)
        if revoke:
            session_registry.update_consent(session.session_id, ConsentInput(
                policy_version="test", camera=False, microphone=False, live_stream=False))
    finally:
        release.set()
        await asyncio.wait_for(task, 2)
    assert len(jobs) == (0 if revoke else 1)


@pytest.mark.asyncio
async def test_delivery_timeout_drops_one_frame_and_keeps_encoder_alive(monkeypatch, caplog):
    from app.services.livekit import rtc_video_track as module
    from app.core.datetime_utils import utc_now

    first_attempt, second_delivered = asyncio.Event(), asyncio.Event()
    received = []

    class Stream:
        index = 0
        def __aiter__(self):
            return self
        async def __anext__(self):
            self.index += 1
            if self.index == 2:
                await first_attempt.wait()
            elif self.index > 2:
                await second_delivered.wait()
                raise StopAsyncIteration
            return self.index
        async def aclose(self):
            pass

    monkeypatch.setattr(module, "_frame_event_to_jpeg_packet",
        lambda index, **kwargs: VideoFramePacket(bytes([index]), "image/jpeg", utc_now()))

    async def sink(packet):
        if packet.image_bytes == b"\x01":
            first_attempt.set()
            raise TimeoutError("private details must not be logged")
        received.append(packet)
        second_delivered.set()

    source = RtcVideoTrackSource(track=MagicMock(), loop=asyncio.get_running_loop(),
        video_stream_factory=lambda *_: Stream(), min_emit_interval_s=0)
    with caplog.at_level(logging.WARNING):
        source.start_async(sink)
        await asyncio.wait_for(second_delivered.wait(), 2)
        await asyncio.wait_for(source._task, 2)
    assert len(received) == 1
    assert source.metrics()["delivery_errors"] == 1
    assert source.metrics()["pump_errors"] == 0
    assert "private details" not in caplog.text


def test_coordinator_retries_ownership_timeout_but_recognizes_revocation(session_registry, monkeypatch):
    from app.services.livekit.room_subscriber import LiveKitRtcCoordinator
    from app.config import Settings
    session, _ = session_registry.create_session(ConsentInput(
        policy_version="test", camera=True, microphone=False, live_stream=True))
    coordinator = LiveKitRtcCoordinator(settings=Settings(_env_file=None),
        registry=session_registry, consumer=MagicMock(), loop=MagicMock())
    assert coordinator._target_is_current(session.room_name) is True
    original = session_registry.media_snapshot
    def unavailable(sid):
        raise TimeoutError("Database ownership wait exceeded")
    monkeypatch.setattr(session_registry, "media_snapshot", unavailable)
    assert coordinator._target_is_current(session.room_name) is None
    monkeypatch.setattr(session_registry, "media_snapshot", original)
    session_registry.update_consent(session.session_id, ConsentInput(
        policy_version="test", camera=False, microphone=False, live_stream=False))
    assert coordinator._target_is_current(session.room_name) is False
