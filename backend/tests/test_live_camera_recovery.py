"""Live stream freshness under slow inference; synthetic frames, no models."""

import asyncio
import threading
from types import SimpleNamespace

import pytest

from app.services.vision.ingest_worker import FrameIngestWorker
from app.services.livekit.rtc_video_track import RtcVideoTrackSource
from tests.test_livekit_frame_sampler import (  # noqa: F401
    _CapturingWorker, _live, _p, detector, sampler_stack,
)


def test_slow_ocr_does_not_make_every_following_frame_an_ocr_frame(sampler_stack):
    sampler, _, mono, registry, clock = sampler_stack
    worker = _CapturingWorker()
    sampler._worker = worker
    sid, room, identity = _live(registry)
    sub = sampler.bind_subscription(room, identity)
    sampler.on_video_frame(sub, _p(clock))
    first = worker.jobs[-1]
    assert first.run_ocr

    # OCR slower than its start-based cadence makes the next frame OCR again.
    # Repeating that pattern can leave every completed capture outside 15 s.
    mono.advance(20)
    clock.advance(20)
    sampler._on_worker_complete(first, True)
    sampler.on_video_frame(sub, _p(clock, color=(20, 30, 40)))
    assert not worker.jobs[-1].run_ocr
    assert worker.jobs[-1].captured_at == clock()
    sampler._on_worker_complete(worker.jobs[-1], True)
    mono.advance(5)
    clock.advance(5)
    sampler.on_video_frame(sub, _p(clock, color=(30, 40, 50)))
    assert worker.jobs[-1].run_ocr


@pytest.mark.asyncio
async def test_continuing_stream_recovers_with_new_capture_after_blocked_ocr(
    sampler_stack, memory_store, monkeypatch,
):
    sampler, _, mono, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    worker = FrameIngestWorker(ingestion, on_complete=sampler._on_worker_complete)
    sampler._worker = worker
    sid, room, identity = _live(registry)
    sub = sampler.bind_subscription(room, identity)
    entered, release = threading.Event(), threading.Event()
    original_read = ingestion._runtime.pipeline().ocr.read

    def blocked_read(*args):
        entered.set()
        assert release.wait(5)
        return original_read(*args)

    monkeypatch.setattr(ingestion._runtime.pipeline().ocr, "read", blocked_read)
    worker.start()
    first_capture = clock()
    try:
        sampler.on_video_frame(sub, _p(clock))
        assert await asyncio.to_thread(entered.wait, 2)
        first_done = ingestion._sessions[sid].in_flight_done
        # This is the exact instance whose ingest() is running in the worker.
        await asyncio.to_thread(ingestion.wait_for_current_frame, sid, timeout_seconds=0.02)
        assert ingestion.counters["current_frame_wait_timeout"] == 1
        assert ingestion.metrics()["frame_flow"]["in_flight"] == 1
        mono.advance(20)
        clock.advance(20)
        # Keep one newest waiting capture instead of dropping every live frame.
        for value in range(3):
            sampler.on_video_frame(sub, _p(clock, color=(value, 20, 40)))
        assert sampler.metrics.dropped_queue_full == 0
        assert worker._queue.qsize() == 1
        release.set()
        await asyncio.wait_for(worker._queue.join(), 2)
        old = memory_store.list_recent_frame_evidence(sid, limit=1)[0]
        assert old.captured_at == clock()  # waiting capture really analysed
        flow = ingestion.metrics()["frame_flow"]
        assert flow["capture_age_at_start_seconds"] == 0
        assert flow["capture_age_at_completion_seconds"] == 0
        assert flow["newest_observation_capture_age_seconds"] == 0

        # Newest arriving capture replaces the dropped frames after recovery;
        # the slow completion and its old pixels are never re-dated.
        mono.advance(1)
        clock.advance(1)
        for value in range(4):
            sampler.on_video_frame(sub, _p(clock, color=(40 + value, 50, 60)))
            await asyncio.wait_for(worker._queue.join(), 2)
            current = memory_store.list_recent_frame_evidence(sid, limit=1)[0]
            assert current.captured_at == clock()
            assert current.provenance.ocr.status == "skipped"
            assert first_done.is_set()
            assert ingestion._sessions[sid].in_flight_done is not first_done
            mono.advance(1)
            clock.advance(1)
        assert worker.stats.processed == 6
        assert sampler.metrics.received == 8
        assert ingestion.counters["processing_completed"] == 6
        assert ingestion.metrics()["frame_flow"]["in_flight"] == 0
    finally:
        release.set()
        await worker.stop()


def test_capabilities_exposes_content_free_live_flow(secure_client, sampler_stack):
    sampler, _, _, _, _ = sampler_stack
    source = RtcVideoTrackSource(track=None, loop=None)
    source._metrics.update(received=24, emitted=2, skipped_cadence=22)
    secure_client.app.state.livekit_media_runtime = SimpleNamespace(
        sampler=sampler,
        consumer=SimpleNamespace(active=SimpleNamespace(source=source)),
    )
    worker = FrameIngestWorker(sampler._ingestion)
    secure_client.app.state.frame_ingest_worker = worker
    payload = secure_client.get("/api/v1/capabilities").json()
    live = payload["livekit"]
    assert live["video_source"]["received"] == 24
    assert live["video_source"]["captured_at_basis"] == "backend_receipt_before_encoding"
    assert live["sampler"]["sampled"] == 0
    assert live["ingest_worker"]["running"] is False
    assert "frame_flow" in sampler._ingestion.metrics()
    assert sampler._ingestion.metrics()["counters"]["current_frame_wait_completed"] == 0
    del secure_client.app.state.livekit_media_runtime
    del secure_client.app.state.frame_ingest_worker
