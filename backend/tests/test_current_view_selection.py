"""Current-view handoff/selection races; synthetic pixels and fake models only."""

import time

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.questions.question_service import QuestionService
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.test_livekit_frame_sampler import (  # noqa: F401
    _live, _p, detector, sampler_stack,
)


def service(store, ingestion, clock):
    return QuestionService(
        store=store, vlm=GroundedTemplateProvider(clock=clock), clock=clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="grounded", ARABIC_ANSWER_DRAFT_ENABLED=True),
        current_frames=ingestion.current_frames,
    )


def ask(sid, language="en", text=None):
    return QuestionCreate(session_id=sid, language=language, question_text=text or (
        "What is in front of me?" if language == "en" else "ماذا ترى أمامي؟"
    ))


@pytest.mark.parametrize("language", ["en", "ar"])
def test_completion_between_store_and_cache_reads_does_not_lose_evidence(
    sampler_stack, memory_store, monkeypatch, language,
):
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    original = memory_store.list_recent_frame_evidence
    outcomes = []
    triggered = False
    first_capture = clock()

    def read_then_complete(session_id, **kwargs):
        nonlocal triggered
        snapshot = original(session_id, **kwargs)
        if not triggered:
            triggered = True
            packet = _p(clock)
            outcomes.append(ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
                content_type=packet.content_type, captured_at=packet.captured_at, run_ocr=True))
            clock.advance(0.25)
            newer = _p(clock, color=(80, 100, 120))
            ingestion.preview_ingest(session_id=sid, image_bytes=newer.image_bytes,
                content_type=newer.content_type, captured_at=newer.captured_at)
        return snapshot

    monkeypatch.setattr(memory_store, "list_recent_frame_evidence", read_then_complete)
    response = service(memory_store, ingestion, clock).answer_question(ask(sid, language))
    assert response.uncertainty.reason_code != "current_frame_analysis_pending"
    assert response.evidence_refs[0].frame_id == outcomes[0].frame_id
    assert response.evidence_refs[0].captured_at == first_capture
    assert response.evidence_refs[0].detection_labels == ["door"]


def test_older_cached_capture_cannot_overwrite_refreshed_stored_capture(sampler_stack, memory_store):
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    packet = _p(clock)
    original = ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock(), run_ocr=True).evidence
    cached = ingestion._vlm_frame_cache.get(sid, original.frame_id)
    ingestion._vlm_frame_cache.put(sid, original.frame_id, cached.rgb, cached.width, cached.height,
                                    evidence=original)
    clock.advance(14)
    # A near-duplicate refresh writes metadata before updating the RGB cache.
    # The result really analysed a new capture; the cached image is still old.
    refreshed = original.model_copy(update={"captured_at": clock()})
    memory_store.refresh_frame(refreshed)
    response = service(memory_store, ingestion, clock).answer_question(ask(sid))
    assert response.evidence_refs[0].captured_at == refreshed.captured_at


def test_smol_rejects_pixels_from_previous_capture_of_reused_id(sampler_stack):
    from pathlib import Path
    from app.schemas.vlm import EvidenceFrame
    from app.services.vlm.smol_vlm_provider import SmolVlmProvider

    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    cache = ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    packet = _p(clock)
    old = ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock(), run_ocr=True).evidence
    image = cache.get(sid, old.frame_id)
    cache.put(sid, old.frame_id, image.rgb, image.width, image.height, evidence=old)
    clock.advance(1)
    refreshed = old.model_copy(update={"captured_at": clock()})
    provider = SmolVlmProvider(Path("unused"), image_cache=cache, clock=clock)
    assert provider._primary_frame_image(sid, EvidenceFrame.from_frame_evidence(refreshed)) is None


def test_read_text_and_appearance_reject_previous_capture_pixels(sampler_stack, memory_store, monkeypatch):
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    packet = _p(clock)
    old = ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock(), run_ocr=False).evidence
    clock.advance(1)
    # The near-duplicate metadata write can become visible before its new RGB.
    memory_store.refresh_frame(old.model_copy(update={"captured_at": clock()}))
    monkeypatch.setattr(ingestion._runtime.pipeline(), "read_text",
                        lambda _: pytest.fail("Previous-capture pixels must not receive a newer OCR timestamp"))
    assert ingestion.read_latest_text(sid).reason_code == "frame_changed"
    assert ingestion.analyze_latest_appearance(sid) is None


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("kind", ["scene", "read_text"])
def test_pending_preview_keeps_relevant_completed_frame_and_new_scene_supersedes_it(
    sampler_stack, memory_store, monkeypatch, language, kind,
):
    sampler, _, mono, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    cache = ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    packet = _p(clock)
    first = ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock(), run_ocr=True).evidence
    clock.advance(4)
    mono.advance(4)
    packet = _p(clock, color=(80, 100, 120))
    ingestion.preview_ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock())
    text = None if kind == "scene" else ("Read the text" if language == "en" else "اقرأ النص")
    questions = service(memory_store, ingestion, clock)
    timings = []
    for _ in range(20):
        started = time.perf_counter()
        response = questions.answer_question(ask(sid, language, text))
        timings.append((time.perf_counter() - started) * 1000)
        assert response.evidence_refs[0].frame_id == first.frame_id
        assert response.evidence_refs[0].captured_at == first.captured_at
    print(f"{language}/{kind}: completed capture age=4 s, preview age=0 s, "
          f"selection/answer max={max(timings):.2f} ms")

    # A completed empty analysis of the changed scene must replace the earlier
    # door/EXIT evidence, rather than falling back to the positive old result.
    pipeline = ingestion._runtime.pipeline()
    monkeypatch.setattr(pipeline.detector, "detect", lambda _: [])
    monkeypatch.setattr(pipeline.ocr, "read", lambda *_: [])
    changed = ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock(), run_ocr=True).evidence
    clock.advance(1)
    preview = _p(clock, color=(100, 110, 120))
    ingestion.preview_ingest(session_id=sid, image_bytes=preview.image_bytes,
        content_type=preview.content_type, captured_at=clock())
    response = questions.answer_question(ask(sid, language, text))
    assert response.evidence_refs[0].frame_id == changed.frame_id
    assert response.evidence_refs[0].captured_at == changed.captured_at
    assert not response.evidence_refs[0].detection_labels
    assert not response.evidence_refs[0].ocr_snippets
    assert cache.get(sid, changed.frame_id).evidence.captured_at == changed.captured_at


def test_stopped_delivery_expires_evidence_despite_nonzero_cumulative_counters(sampler_stack, memory_store):
    sampler, _, _, registry, clock = sampler_stack
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    sid, _, _ = _live(registry)
    packet = _p(clock)
    completed = ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock(), run_ocr=True).evidence
    clock.advance(1)
    packet = _p(clock, color=(80, 100, 120))
    ingestion.preview_ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=clock())
    questions = service(memory_store, ingestion, clock)
    clock.advance(13)
    # A 14-second-old observation is still current under the unchanged rule.
    assert questions.answer_question(ask(sid, "ar")).evidence_refs[0].frame_id == completed.frame_id
    clock.advance(1)
    assert questions.answer_question(ask(sid)).evidence_refs[0].frame_id == completed.frame_id
    clock.advance(0.01)
    assert questions.answer_question(ask(sid)).uncertainty.reason_code == "current_frame_analysis_pending"
    clock.advance(1.99)
    response = questions.answer_question(ask(sid))
    assert response.uncertainty.reason_code == "no_current_evidence"
    before = ingestion.metrics()
    assert before["counters"]["processing_completed"] == 1
    assert before["frame_flow"]["newest_preview_capture_age_seconds"] == 16
    assert before["frame_flow"]["newest_observation_capture_age_seconds"] == 17
    assert ingestion.current_frames(sid) == []
    assert registry.get_session(sid).status == "active"  # stopped != ended
    registry.end_session(sid)
    assert registry.get_session(sid).status == "ended"
    ingestion.forget_session(sid)
    after = ingestion.metrics()
    assert after["counters"]["processing_completed"] == 1  # lifetime counter
    assert after["frame_flow"]["newest_observation_capture_age_seconds"] is None
