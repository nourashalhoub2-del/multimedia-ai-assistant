"""T2B scheduling, freshness and privacy regressions; generated pixels only."""
import asyncio
import json
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.questions.question_service import QuestionService
from app.services.vision.ingest_worker import FrameIngestJob, FrameIngestWorker
from app.services.vision.ingestion import IngestOutcome
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.test_livekit_frame_sampler import _live, _p, detector, sampler_stack  # noqa: F401


def questions(ingestion, store, clock):
    return QuestionService(store=store, vlm=GroundedTemplateProvider(clock=clock),
        settings=Settings(_env_file=None, VLM_PROVIDER="grounded"), clock=clock,
        current_frames=ingestion.current_frames, filter_current_scene=ingestion.filter_current_scene,
        wait_for_current_frame=ingestion.wait_for_current_frame, diagnostics=ingestion.question_diagnostics,
        visual_memory=ingestion._memory)


def ingest(ingestion, sid, packet, ocr=True):
    return ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=packet.captured_at, run_ocr=ocr)


@pytest.mark.parametrize("values,expected", [({"VISION_DETECTION_MIN_CONFIDENCE": .31}, .31),
    ({"VISION_DETECTOR_MIN_CONFIDENCE": .42}, .42),
    ({"VISION_DETECTOR_MIN_CONFIDENCE": .42, "VISION_DETECTION_MIN_CONFIDENCE": .31}, .42)])
def test_threshold_alias_compatibility(values, expected):
    assert Settings(_env_file=None, **values).vision_detection_min_confidence == expected


def test_stationary_exact_pixels_are_reanalysed_without_forging_time(sampler_stack, memory_store):
    sampler, _, mono, registry, clock = sampler_stack
    service = sampler._ingestion
    service._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    original = _p(clock)
    first = ingest(service, sid, original)
    assert ingest(service, sid, original).status == "duplicate"  # same capture retry
    for _ in range(20):
        mono.advance(2); clock.advance(2)
        packet = replace(original, captured_at=clock())
        current = ingest(service, sid, packet)
        assert current.evidence.captured_at == packet.captured_at
        assert current.frame_id != first.frame_id
    assert service.counters["completed_detection"] == 21
    assert service.counters["duplicate"] == 1
    assert len(service._vlm_frame_cache._by_session[sid]) <= 8
    response = questions(service, memory_store, clock).answer_question(QuestionCreate(
        session_id=sid, question_text="What is in front of me?", language="en"))
    assert response.evidence_refs[0].captured_at == clock()


def test_scene_change_invalidates_previous_labels_before_new_detection(sampler_stack, memory_store):
    sampler, _, mono, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    first = ingest(ingestion, sid, _p(clock, color=(220, 20, 20)))
    mono.advance(2); clock.advance(2)
    preview = _p(clock, color=(20, 20, 220))
    ingestion.preview_ingest(session_id=sid, image_bytes=preview.image_bytes,
                            content_type=preview.content_type, captured_at=clock())
    ask = QuestionCreate(session_id=sid, question_text="What is in front of me?", language="en")
    response = questions(ingestion, memory_store, clock).answer_question(ask)
    assert response.uncertainty.reason_code == "current_frame_analysis_pending"
    assert response.evidence_refs[0].frame_id != first.frame_id
    assert not response.evidence_refs[0].detection_labels
    find = questions(ingestion, memory_store, clock).answer_question(QuestionCreate(
        session_id=sid, question_text="Is there a door in front of me?", language="en"))
    assert find.uncertainty.reason_code == "door_state_absent"
    assert find.answer_text == "I don't see a door right now."
    assert not find.evidence_refs  # The previous scene's door is never reused.
    assert ingestion.filter_current_scene(uuid4(), [first.evidence]) == []
    # The old observation remains stored with its original capture timestamp.
    assert memory_store.list_recent_frame_evidence(sid)[0].captured_at == first.evidence.captured_at
    clock.advance(20)
    history = questions(ingestion, memory_store, clock).answer_question(QuestionCreate(
        session_id=sid, question_text="What objects did you see earlier?", language="en"))
    assert history.uncertainty.reason_code == "historical_evidence"
    assert history.evidence_refs[0].frame_id == first.frame_id


def test_raw_preview_does_not_satisfy_completed_detection_wait(sampler_stack, monkeypatch):
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    entered, release = threading.Event(), threading.Event()
    pipeline = ingestion._runtime.pipeline()
    detect = pipeline.detector.detect
    def blocked(image):
        entered.set()
        assert release.wait(3)
        return detect(image)
    monkeypatch.setattr(pipeline.detector, "detect", blocked)
    with ThreadPoolExecutor(2) as pool:
        active = pool.submit(ingest, ingestion, sid, _p(clock))
        try:
            assert entered.wait(1)
            started = time.perf_counter()
            ingestion.wait_for_current_frame(sid, timeout_seconds=.05)
            assert time.perf_counter() - started >= .04
            assert ingestion.counters["current_frame_wait_timeout"] == 1
        finally:
            release.set()
        active.result(timeout=3)
    ingestion.wait_for_current_frame(sid)
    assert ingestion.counters["current_frame_waits"] == 1  # no wait when ready


@pytest.mark.asyncio
async def test_latest_live_replacement_protects_active_inference_and_other_sessions():
    entered, release = threading.Event(), threading.Event()
    seen = []
    class Ingestion:
        def ingest(self, **kwargs):
            seen.append(kwargs["image_bytes"])
            if len(seen) == 1:
                entered.set(); assert release.wait(3)
            return IngestOutcome("complete", uuid4(), None, (), (), {}, True)
    completed = []
    worker = FrameIngestWorker(Ingestion(), queue_max=1, on_complete=lambda j, ok: completed.append(j))
    from datetime import datetime, timezone
    sid = uuid4(); now = datetime.now(timezone.utc)
    def job(n, session=sid):
        return FrameIngestJob(session, bytes([n]), "image/png", now + timedelta(seconds=n), False)
    worker.start()
    try:
        assert worker.submit_live(job(1))
        assert await asyncio.to_thread(entered.wait, 1)
        assert worker.submit_live(job(2))
        assert worker.submit_live(job(3))
        assert not worker.submit_live(job(4, uuid4()))  # cannot evict another session
        assert seen == [b"\x01"]  # active inference was never cancelled/replaced
        assert worker._queue.qsize() == 1
        release.set()
        await asyncio.wait_for(worker._queue.join(), 3)
        assert seen == [b"\x01", b"\x03"]
        assert worker.stats.replaced_waiting == 1
        assert sum(j.superseded for j in completed) == 1
        assert worker.stats.max_queue_wait_ms >= 0
    finally:
        release.set(); await worker.stop()


def test_question_diagnostics_do_not_log_question_or_scene(sampler_stack, memory_store, caplog, monkeypatch):
    from app.services.questions.question_service import diagnostic_logger
    monkeypatch.setattr(diagnostic_logger, "propagate", True)
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    result = ingest(ingestion, sid, _p(clock))
    with caplog.at_level(logging.INFO):
        questions(ingestion, memory_store, clock).answer_question(QuestionCreate(
            session_id=sid, question_text="What is in front of me?", language="en"))
    raw = next(r.message.split("question_diagnostics ")[1] for r in caplog.records
               if r.message.startswith("question_diagnostics "))
    data = json.loads(raw)
    assert data["selected_frame_id"] == str(result.frame_id)
    assert data["latest_detection_age_seconds"] == 0
    assert data["selection_reason"] == "completed_detection_available"
    assert data["total_question_ms"] >= 0
    assert str(sid) not in raw and "What is" not in raw and "EXIT" not in raw


def test_reading_uses_ocr_workflow_without_waiting_for_detection(sampler_stack, memory_store):
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    ingest(ingestion, sid, _p(clock))
    read = []
    def forbidden_wait(_):
        pytest.fail("Reading must use its dedicated OCR readiness/refresh path")
    service = QuestionService(store=memory_store, vlm=GroundedTemplateProvider(clock=clock),
        settings=Settings(_env_file=None, VLM_PROVIDER="grounded"), clock=clock,
        wait_for_current_frame=forbidden_wait, prepare_current_text=lambda _: read.append(True))
    answer = service.answer_question(QuestionCreate(session_id=sid, question_text="Read the text", language="en"))
    assert read == [True]
    assert answer.evidence_refs[0].ocr_snippets == ["EXIT"]


def test_inference_gate_serves_waiters_in_order_without_overlap():
    from app.services.inference_gate import InferenceGate
    gate = InferenceGate()
    order = []
    def run(name):
        with gate.hold(name):
            order.append(name)
    with ThreadPoolExecutor(2) as pool:
        with gate.hold("active"):
            first = pool.submit(run, "detection")
            deadline = time.monotonic() + 1
            while len(gate._waiting) != 1:
                assert time.monotonic() < deadline
                time.sleep(.001)
            second = pool.submit(run, "speech")
            while len(gate._waiting) != 2:
                assert time.monotonic() < deadline
                time.sleep(.001)
            with gate.hold("nested"):  # reentrancy never queues behind itself
                pass
        first.result(timeout=1); second.result(timeout=1)
    assert order == ["detection", "speech"]
    assert gate.stats()["max_concurrent"] == 1
    assert gate.stats()["wait_seconds_by_stage"]["detection"] >= 0
