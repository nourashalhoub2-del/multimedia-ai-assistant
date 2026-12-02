"""Capture-version, repeated-session and contention regressions; synthetic data."""
import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor, CancelledError
from pathlib import Path
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.questions.question_service import QuestionService
from app.services.vision.providers import RawDetection
from app.services.vision.ingest_worker import FrameIngestWorker
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.test_livekit_frame_sampler import _live, _p, detector, sampler_stack  # noqa: F401
from tests.test_vision_pipeline_embeddings import _FakeEmbedder
from tests.test_frame_ingestion_api import frame_client, ingestion, monotonic  # noqa: F401


def service(ingestion, store, clock):
    return QuestionService(store=store, settings=Settings(_env_file=None, VLM_PROVIDER="grounded"),
        vlm=GroundedTemplateProvider(clock=clock), clock=clock,
        current_frames=ingestion.current_frames, filter_current_scene=ingestion.filter_current_scene,
        wait_for_current_frame=ingestion.wait_for_current_frame, prepare_current_text=ingestion.read_latest_text,
        diagnostics=ingestion.question_diagnostics, visual_memory=ingestion._memory)


@pytest.mark.asyncio
async def test_sixty_second_stationary_session_overlay_question_and_ocr(sampler_stack, memory_store):
    sampler, _, mono, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    cache = ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    pipeline = ingestion._runtime.pipeline(); pipeline.embedder = _FakeEmbedder()
    class Detector:
        name, model_version, labels = "synthetic", "1", frozenset({"laptop", "cup"})
        label = "laptop"
        def detect(self, _):
            return [RawDetection(self.label, .95, (.2, .2, .8, .8), normalized=True)]
    detector = pipeline.detector = Detector()
    sid, room, identity = _live(registry)
    sub = sampler.bind_subscription(room, identity)
    worker = FrameIngestWorker(ingestion, queue_max=1, on_complete=sampler._on_worker_complete)
    sampler._worker = worker; worker.start()
    questions = service(ingestion, memory_store, clock)
    ask = QuestionCreate(session_id=sid, question_text="What is in front of me?", language="en")
    answered = 0
    try:
        for second in range(0, 62, 2):
            sampler.on_video_frame(sub, _p(clock))
            await asyncio.wait_for(worker._queue.join(), 2)
            if second % 10 == 0:
                responses = await asyncio.gather(*[asyncio.to_thread(questions.answer_question, ask) for _ in range(5)])
                for response in responses:
                    assert "laptop" in response.answer_text.lower()
                    assert response.uncertainty.reason_code != "current_frame_analysis_pending"
                    overlay = ingestion.current_observations(sid)[0]
                    assert (response.evidence_refs[0].frame_id, response.evidence_refs[0].captured_at) == (overlay.frame_id, overlay.captured_at)
                    assert cache.get(sid, overlay.frame_id, overlay.captured_at) is not None
                    answered += 1
                reading = questions.answer_question(QuestionCreate(session_id=sid, question_text="Read the text", language="en"))
                assert "EXIT" in reading.answer_text
            mono.advance(2); clock.advance(2)
        assert answered >= 5
        assert ingestion.counters["near_duplicate"] >= 1
        assert len(cache._by_session[sid]) <= 8
        detector.label = "cup"
        sampler.on_video_frame(sub, _p(clock, color=(20, 30, 220)))
        await asyncio.wait_for(worker._queue.join(), 2)
        response = questions.answer_question(ask)
        assert "cup" in response.answer_text and "laptop" not in response.answer_text
        clock.advance(16)
        assert ingestion.current_observations(sid) == []
        assert questions.answer_question(ask).uncertainty.reason_code != "current_frame_analysis_pending"
    finally:
        await worker.stop()


def test_ocr_capture_survives_cadence_skipped_refreshes(sampler_stack, memory_store):
    sampler, _, mono, registry, clock = sampler_stack
    ingestion = sampler._ingestion; cache = ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    pipeline = ingestion._runtime.pipeline(); pipeline.embedder = _FakeEmbedder()
    sid, _, _ = _live(registry)
    def ingest(ocr):
        packet = _p(clock)
        return ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes, content_type=packet.content_type,
                                captured_at=packet.captured_at, run_ocr=ocr)
    first = ingest(True); original_capture = first.evidence.captured_at
    for _ in range(10):
        mono.advance(1); clock.advance(1)
        ingest(False)
    assert cache.get(sid, first.frame_id, original_capture).evidence.ocr_lines
    assert len(cache._by_session[sid]) <= 8
    assert ingestion._ocr_slot.acquire(False)
    try:
        answer = service(ingestion, memory_store, clock).answer_question(QuestionCreate(
            session_id=sid, question_text="Read the text", language="en"))
        assert "EXIT" in answer.answer_text
        assert answer.evidence_refs[0].captured_at == original_capture
    finally:
        ingestion._ocr_slot.release()


@pytest.mark.parametrize("error", [RuntimeError("synthetic"), CancelledError()])
def test_gate_released_after_exception_or_cancellation(error):
    from app.services.inference_gate import InferenceGate
    gate = InferenceGate()
    with pytest.raises(type(error)):
        with gate.hold("model"):
            raise error
    with gate.hold("next", blocking=False):
        assert gate.stats()["active"] == 1
    assert gate.stats()["active"] == 0


def test_stt_busy_does_not_accumulate_waiting_requests(tmp_path):
    from app.services.speech.providers import FasterWhisperStt, SpeechUnavailable
    from app.services.speech.audio import validate_wav
    from tests.test_faster_whisper_stt import _FakeModel, _wav_16k
    entered, release = threading.Event(), threading.Event()
    model = _FakeModel(); transcribe = model.transcribe
    def blocked(*args, **kwargs):
        entered.set(); assert release.wait(2)
        return transcribe(*args, **kwargs)
    model.transcribe = blocked
    stt = FasterWhisperStt(str(tmp_path), model_factory=lambda *_: model)
    with ThreadPoolExecutor(1) as pool:
        active = pool.submit(stt.transcribe, validate_wav(_wav_16k()), "en")
        try:
            assert entered.wait(1)
            for _ in range(5):
                with pytest.raises(SpeechUnavailable, match="stt_busy"):
                    stt.transcribe(validate_wav(_wav_16k()), "en")
        finally: release.set()
        active.result(timeout=2)
    assert stt.transcribe(validate_wav(_wav_16k()), "en").text


def test_current_observation_api_uses_completed_live_cache(frame_client, ingestion, fake_clock):
    from tests.test_frame_ingestion_api import start, send
    sid, token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200
    response = frame_client.get(f"/api/v1/sessions/{sid}/observations?current=true&limit=1",
                                headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["observations"][0]["detection"]["status"] == "ok"
    fake_clock.advance(16)
    assert frame_client.get(f"/api/v1/sessions/{sid}/observations?current=true",
        headers={"Authorization": f"Bearer {token}"}).json()["observations"] == []


def test_smol_failure_can_recover_on_next_request(sampler_stack, memory_store):
    from app.schemas.vlm import EvidenceFrame, QuestionContext
    from app.services.vlm.smol_vlm_provider import SmolVlmProvider
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion; ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry); packet = _p(clock)
    result = ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes, content_type=packet.content_type,
                               captured_at=packet.captured_at)
    calls = []
    def infer(context, selection, **kwargs):
        calls.append(1)
        if len(calls) == 1: raise TimeoutError()
        return "door", [selection.current[0].frame_id], "low"
    provider = SmolVlmProvider(Path("synthetic"), inferencer=infer,
                               image_cache=ingestion._vlm_frame_cache, clock=clock)
    context = QuestionContext(session_id=sid, question_text="What is in front of me?", language="en",
                              evidence_frames=[EvidenceFrame.from_frame_evidence(result.evidence)])
    assert provider.generate_answer(context).uncertainty.reason_code == "inference_timeout"
    assert provider.generate_answer(context).uncertainty.reason_code == "model_answer"
