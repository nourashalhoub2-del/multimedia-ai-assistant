"""Actual sampler/admission mismatch; synthetic frames, no model loading."""

import asyncio

import pytest

from app.config import Settings
from app.services.livekit.media_runtime import build_livekit_media_runtime
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.vision.ingest_worker import FrameIngestWorker
from app.services.vision.ingest_worker import FrameIngestJob
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from tests.test_livekit_frame_sampler import (  # noqa: F401
    _live, _p, detector, sampler_stack,
)


@pytest.mark.asyncio
async def test_runtime_analysis_respects_ingestion_limit_without_throttling_previews(sampler_stack):
    original, _, mono, registry, clock = sampler_stack
    ingestion = original._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    ingestion._limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60, clock=clock)
    worker = FrameIngestWorker(ingestion)
    runtime = build_livekit_media_runtime(
        Settings(_env_file=None, FRAME_RATE_LIMIT_PER_MINUTE=30),
        registry=registry, ingestion=ingestion, ingest_worker=worker,
        loop=asyncio.get_running_loop(),
    )
    sampler = runtime.sampler
    sampler._monotonic = mono
    worker._on_complete = sampler._on_worker_complete
    sid, room, identity = _live(registry)
    sub = sampler.bind_subscription(room, identity)
    worker.start()
    try:
        for index in range(60):
            # Unique bytes; use fake time to exercise a full admission window.
            sampler.on_video_frame(sub, _p(clock, color=(80 + index, 100, 120)))
            await asyncio.wait_for(worker._queue.join(), 3)
            clock.advance(1)
            mono.advance(1)
        assert worker.stats.submitted == 30
        assert worker.stats.preview_submitted == 60
        assert ingestion.counters.get("rejected_rate_limit", 0) == 0
        assert worker.stats.failures == 0
    finally:
        await worker.stop()


@pytest.mark.asyncio
async def test_admission_rejection_is_classified_and_recovers(sampler_stack):
    original, detector, mono, registry, clock = sampler_stack
    ingestion = original._ingestion
    ingestion._limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60, clock=clock)
    sid, _, _ = _live(registry)
    worker = FrameIngestWorker(ingestion)

    async def run(color):
        packet = _p(clock, color=color)
        return await worker._run_job(FrameIngestJob(sid, packet.image_bytes, packet.content_type, packet.captured_at))

    assert await run((80, 100, 120))
    assert not await run((90, 100, 120))
    assert detector.calls == 1  # rejected before detection or storage
    assert worker.stats.failures == 0
    assert worker.stats.rejected == 1
    assert worker.stats.rejection_details == {"admission:TooManyRequestsError:frame_rate_limited": 1}
    clock.advance(60)
    mono.advance(60)
    assert await run((100, 110, 120))
    assert detector.calls == 2


@pytest.mark.asyncio
async def test_storage_failure_preserves_live_detection_and_next_job_recovers(
    sampler_stack, memory_store, monkeypatch, caplog,
):
    sampler, detector, mono, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, room, identity = _live(registry)
    sub = sampler.bind_subscription(room, identity)
    record = ingestion._memory.record
    def broken(*args, **kwargs):
        raise RuntimeError("PRIVATE_FRAME_TEXT_MUST_NOT_BE_LOGGED")
    monkeypatch.setattr(ingestion._memory, "record", broken)
    worker = FrameIngestWorker(ingestion, on_complete=sampler._on_worker_complete)
    sampler._worker = worker
    worker.start()
    try:
        sampler.on_video_frame(sub, _p(clock))
        await asyncio.wait_for(worker._queue.join(), 3)
        assert detector.calls == 1
        assert any(f.detections for f in ingestion.current_frames(sid))
        assert not memory_store.list_recent_frame_evidence(sid)
        assert ingestion._sessions[sid].in_flight_done.is_set()
        assert worker.stats.failure_details == {"storage:RuntimeError": 1}
        assert worker.stats.failures == 1
        assert "PRIVATE_FRAME_TEXT_MUST_NOT_BE_LOGGED" not in caplog.text
        monkeypatch.setattr(ingestion._memory, "record", record)
        clock.advance(2)
        mono.advance(2)
        sampler.on_video_frame(sub, _p(clock, color=(100, 110, 120)))
        await asyncio.wait_for(worker._queue.join(), 3)
        assert worker.running
        assert worker.stats.processed == 2
        assert memory_store.list_recent_frame_evidence(sid)
        assert sampler._sessions[sid].pending == 0
    finally:
        await worker.stop()


@pytest.mark.asyncio
async def test_rtc_stop_from_delivery_loop_never_blocks_waiting_for_same_loop(monkeypatch):
    from app.services.livekit.rtc_video_track import RtcVideoTrackSource
    source = RtcVideoTrackSource(track=None, loop=asyncio.get_running_loop())
    source._task = asyncio.create_task(asyncio.Event().wait())
    closed = []
    class Stream:
        async def aclose(self):
            closed.append(True)
    source._stream = Stream()
    await asyncio.sleep(0)
    blocked_waits = []
    class Future:
        def result(self, timeout):
            blocked_waits.append(timeout)
    def submit(coro, loop):
        coro.close()
        return Future()
    monkeypatch.setattr(asyncio, "run_coroutine_threadsafe", submit)
    try:
        source.stop()
        source.stop()  # connection and consumer may both request cleanup
        assert not blocked_waits  # a blocking wait here deadlocks video/signalling
        await asyncio.wait_for(asyncio.gather(source._task, return_exceptions=True), 1)
        assert source._task.cancelled()
        assert closed == [True]
    finally:
        source._task.cancel()
        await asyncio.gather(source._task, return_exceptions=True)
