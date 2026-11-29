"""Synthetic blocked-stage regressions; no camera media, models or downloads."""

import asyncio
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.schemas.sessions import ConsentInput
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.questions.question_service import QuestionService
from app.services.vision.ingest_worker import FrameIngestWorker, FrameIngestJob
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.test_livekit_frame_sampler import (  # noqa: F401
    _live, _p, detector, sampler_stack,
)
from tests.test_vision_pipeline_embeddings import _FakeEmbedder
from tests.test_frame_ingestion_api import png


async def until(predicate):
    async with asyncio.timeout(3):
        while not predicate():
            await asyncio.sleep(0.005)


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["detection", "ocr", "embedding"])
async def test_preview_and_completed_stages_remain_available_during_slow_inference(
    sampler_stack, memory_store, monkeypatch, stage,
):
    sampler, _, mono, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    pipeline = ingestion._runtime.pipeline()
    pipeline.embedder = _FakeEmbedder()
    owner, method = {
        "detection": (pipeline.detector, "detect"),
        "ocr": (pipeline.ocr, "read"),
        "embedding": (pipeline.embedder, "embed_rgb"),
    }[stage]
    original = getattr(owner, method)
    entered, release = threading.Event(), threading.Event()

    def blocked(*args):
        entered.set()
        assert release.wait(8)
        return original(*args)

    monkeypatch.setattr(owner, method, blocked)
    sid, room, identity = _live(registry)
    sub = sampler.bind_subscription(room, identity)
    worker = FrameIngestWorker(ingestion, on_complete=sampler._on_worker_complete)
    sampler._worker = worker
    service = QuestionService(
        store=memory_store, vlm=GroundedTemplateProvider(clock=clock), clock=clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="grounded", ARABIC_ANSWER_DRAFT_ENABLED=True),
        current_frames=ingestion.current_frames, wait_for_current_frame=ingestion.wait_for_current_frame,
        visual_memory=ingestion._memory,
    )

    def ask(language="en"):
        return service.answer_question(QuestionCreate(
            session_id=sid, question_text="What is in front of me?" if language == "en" else "ماذا ترى أمامي؟",
            language=language,
        ))

    captured = clock()
    worker.start()
    try:
        sampler.on_video_frame(sub, _p(clock))
        assert await asyncio.to_thread(entered.wait, 3)
        assert not memory_store.list_recent_frame_evidence(sid)
        # Detection is usable without waiting for OCR or embeddings.
        first = ask()
        if stage == "detection":
            assert first.uncertainty.reason_code == "current_frame_analysis_pending"
        else:
            assert "door" in first.answer_text.lower()
            assert first.evidence_refs[0].captured_at == captured
            primary = next(f for f in ingestion.current_frames(sid) if f.provenance.detection.status == "ok")
            image = ingestion._vlm_frame_cache.get(sid, primary.frame_id)
            seen = []
            def infer(_loaded, **kwargs):
                seen.append(kwargs)
                assert kwargs["rgb"] == image.rgb
                assert kwargs["detection_labels"] == ["door"]
                return "door", "low"
            monkeypatch.setattr("app.services.vlm.smol_vlm_provider.run_smol_vlm_inference", infer)
            smol = SmolVlmProvider(Path("unused"), clock=clock, image_cache=ingestion._vlm_frame_cache, gate_wait_seconds=0)
            smol._loaded = object()  # mock runtime, no model loading
            context = QuestionContext(session_id=sid, question_text="What is in front of me?", language="en",
                                      evidence_frames=[EvidenceFrame.from_frame_evidence(f)
                                                       for f in ingestion.current_frames(sid)])
            started = time.perf_counter()
            busy = smol.generate_answer(context)
            assert time.perf_counter() - started < 0.5
            assert busy.uncertainty.reason_code == "inference_busy"
            assert not seen
            # Pure stub inference isolates image identity from the busy CPU gate.
            monkeypatch.setattr(smol, "_run_model", smol._run_model_locked)
            answer = smol.generate_answer(context)
            assert answer.uncertainty.reason_code == "model_answer"
            assert answer.evidence_refs[0].frame_id == primary.frame_id
            assert len(seen) == 1
        if stage == "embedding":
            text = ingestion.read_latest_text(sid)
            assert [line.text for line in text.lines] == ["EXIT"]
            # Reading completed OCR intentionally persists metadata before CLIP
            # finishes. This is not completion of the blocked embedding job.
            partial = memory_store.list_recent_frame_evidence(sid)
            assert len(partial) == 1 and partial[0].captured_at == captured
            assert partial[0].clip_embedding is None
            assert partial[0].provenance.embedding.status == "skipped"

        preview_ms = []
        for index in range(10):
            mono.advance(2)
            clock.advance(2)
            payload = png(color=(80 + index, 100, 120), size=(1280, 720))
            started = time.perf_counter()
            sampler.on_video_frame(sub, _p(clock, image=payload))
            await until(lambda: any(f.captured_at == clock() for f in ingestion.current_frames(sid)))
            preview_ms.append((time.perf_counter() - started) * 1000)
        if stage == "embedding":
            partial = memory_store.list_recent_frame_evidence(sid)
            assert len(partial) == 1 and partial[0].captured_at == captured
            assert partial[0].clip_embedding is None
        else:
            assert not memory_store.list_recent_frame_evidence(sid)
        assert ingestion.current_frames(uuid4()) == []
        question_ms = []
        for lang in ("en", "ar"):
            started = time.perf_counter()
            response = ask(lang)
            elapsed = time.perf_counter() - started
            question_ms.append(elapsed * 1000)
            assert elapsed < 0.5
            assert response.uncertainty.reason_code == "current_frame_analysis_pending"
            assert response.evidence_refs[0].captured_at == clock()
        assert ingestion.counters.get("current_frame_waits", 0) == (1 if stage == "detection" else 0)
        assert worker._preview_pending is None
        assert len(ingestion._vlm_frame_cache._by_session[sid]) <= 8

        release.set()
        await asyncio.wait_for(worker._queue.join(), 3)
        stored = memory_store.list_recent_frame_evidence(sid)[0]
        # The latest waiting live capture now replaces the old backlog and is
        # actually analysed after the blocked call finishes (not merely re-dated).
        assert stored.captured_at == clock()
        assert stored.provenance.detection.status == "ok"
        assert stored.clip_embedding is not None
        hits = ingestion._memory.search_similar(sid, stored.clip_embedding)
        assert hits[0].frame_id == stored.frame_id
        fresh = ask()
        assert fresh.evidence_refs[0].captured_at == clock()
        assert worker.stats.replaced_waiting >= 1
        print(f"{stage}: 20 s simulated backlog; preview age=0 s; indexed capture age=20 s; "
              f"1280x720 preview max={max(preview_ms):.1f} ms; question max={max(question_ms):.1f} ms")
    finally:
        release.set()
        await worker.stop()


def test_preview_quality_expiry_and_consent_are_preserved(sampler_stack, monkeypatch):
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache(max_frames_per_session=2)
    sid, _, _ = _live(registry)
    monkeypatch.setattr(ingestion._runtime.pipeline(), "quality_fn",
                        lambda _: SimpleNamespace(score=0.1, issues=("image_too_dark",)))

    ingestion.preview_ingest(session_id=sid, image_bytes=png(), content_type="image/png", captured_at=clock())
    first = ingestion.current_frames(sid)[0]
    assert first.provenance.quality_issues == ["image_too_dark"]
    context = QuestionContext(session_id=sid, question_text="What is in front of me?", language="en",
                              evidence_frames=[EvidenceFrame.from_frame_evidence(first)])
    assert GroundedTemplateProvider(clock=clock).generate_answer(context).uncertainty.reason_code == "image_too_dark"
    assert not first.detections and not first.ocr_lines
    clock.advance(16)
    assert ingestion.current_frames(sid) == []
    ingestion.preview_ingest(session_id=sid, image_bytes=png(), content_type="image/png", captured_at=clock())
    registry.update_consent(sid, ConsentInput(policy_version="t"))
    assert ingestion.current_frames(sid) == []
    ingestion.forget_session(sid)
    assert not ingestion._vlm_frame_cache.current_evidence(sid)


def test_preview_mailbox_replaces_waiting_frame_without_growing_queue(sampler_stack):
    ingestion = sampler_stack[0]._ingestion
    worker = FrameIngestWorker(ingestion)
    for index in range(50):
        job = FrameIngestJob(uuid4(), bytes([index]) * 16, "image/png", sampler_stack[-1]())
        worker.submit_preview(job)
    assert worker._preview_pending is job
    assert worker._queue.qsize() == 0


def test_smol_checks_capture_freshness_after_generation(fake_clock):
    from tests.fixtures.evidence import sample_pipeline_evidence
    frame = EvidenceFrame.from_frame_evidence(sample_pipeline_evidence(captured_at=fake_clock()))
    def infer(context, selection, **kwargs):
        fake_clock.advance(16)
        return "door", [frame.frame_id], "low"
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock, inferencer=infer)
    context = QuestionContext(session_id=uuid4(), question_text="What is in front of me?",
                              language="en", evidence_frames=[frame])
    answer = provider.generate_answer(context)
    assert answer.uncertainty.reason_code == "no_current_evidence"
    assert not answer.evidence_refs
