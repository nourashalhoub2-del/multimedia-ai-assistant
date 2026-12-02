"""Hold-to-Ask snapshot races; scripted processing, no real camera or models."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.questions.question_service import QuestionService
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.test_live_ocr_freshness import (  # noqa: F401
    detector, frame_client, ingestion, monotonic, png, seed,
)


@pytest.fixture
def race(frame_client, ingestion, fake_clock, monotonic, memory_store, monkeypatch):
    sid, old = seed(frame_client, ingestion, fake_clock)
    fake_clock.advance(20)
    monotonic.t += 20
    captured_at = fake_clock()
    entered, release, waiting = threading.Event(), threading.Event(), threading.Event()
    original_process = ingestion._process
    calls = []

    def delayed(*args):
        calls.append(1)
        entered.set()
        assert release.wait(3)
        return original_process(*args)

    monkeypatch.setattr(ingestion, "_process", delayed)
    def wait(session_id):
        ingestion.wait_for_current_frame(session_id)

    def service(callback=wait):
        return QuestionService(store=memory_store, vlm=GroundedTemplateProvider(clock=fake_clock),
            settings=Settings(_env_file=None, VLM_PROVIDER="grounded", ARABIC_ANSWER_DRAFT_ENABLED=True),
            clock=fake_clock, wait_for_current_frame=callback)

    with ThreadPoolExecutor(8) as pool:
        def start(captured=captured_at):
            pending = pool.submit(ingestion.ingest, session_id=sid, image_bytes=png((30, 40, 50)),
                content_type="image/png", captured_at=captured, run_ocr=False)
            assert entered.wait(1)
            done = ingestion._sessions[sid].in_flight_done
            real_wait = done.wait
            def registered_wait(timeout=None):
                waiting.set()
                return real_wait(timeout)
            monkeypatch.setattr(done, "wait", registered_wait)
            return pending

        def ask(language="en", question=None):
            return QuestionCreate(session_id=sid, language=language,
                question_text=question or ("ماذا ترى أمامي؟" if language == "ar" else "What is in front of me?"))

        try:
            yield SimpleNamespace(sid=sid, old=old, captured_at=captured_at, pool=pool, start=start,
                release=release, waiting=waiting, service=service, ask=ask, calls=calls)
        finally:
            release.set()


@pytest.mark.parametrize("language", ["en", "ar"])
def test_question_waits_for_already_processing_frame_then_reloads(race, language):
    ingestion_job = race.start()
    answer_job = race.pool.submit(race.service().answer_question, race.ask(language))
    try:
        assert race.waiting.wait(1)
        assert not answer_job.done()
    finally:
        race.release.set()
    ingestion_result = ingestion_job.result(timeout=2)
    answer = answer_job.result(timeout=2)
    assert answer.language == language
    assert answer.uncertainty.reason_code != "no_current_evidence"
    assert [r.frame_id for r in answer.evidence_refs] == [ingestion_result.frame_id]
    assert answer.evidence_refs[0].captured_at == race.captured_at


def test_no_wait_reproduces_premature_stale_snapshot(race):
    pending = race.start()
    answer = race.service(callback=None).answer_question(race.ask())
    assert answer.uncertainty.reason_code == "no_current_evidence"
    assert not pending.done()


def test_wait_timeout_preserves_honest_uncertainty(race, ingestion):
    pending = race.start()
    service = race.service(callback=lambda sid: ingestion.wait_for_current_frame(sid, timeout_seconds=0.03))
    started = time.monotonic()
    answer = service.answer_question(race.ask())
    assert time.monotonic() - started < 0.5
    assert answer.uncertainty.reason_code == "no_current_evidence"
    assert not pending.done()
    assert ingestion.counters["current_frame_wait_timeout"] == 1


def test_frame_that_expires_during_processing_is_not_made_current(race, fake_clock):
    pending = race.start()
    answer_job = race.pool.submit(race.service().answer_question, race.ask())
    try:
        assert race.waiting.wait(1)
        fake_clock.advance(16)
    finally:
        race.release.set()
    processed = pending.result(timeout=2)
    answer = answer_job.result(timeout=2)
    assert processed.evidence.captured_at == race.captured_at
    assert answer.uncertainty.reason_code == "no_current_evidence"


def test_already_stale_inflight_frame_is_not_waited_for(race, ingestion):
    race.start(captured=race.captured_at - timedelta(seconds=16))
    answer = race.service().answer_question(race.ask())
    assert answer.uncertainty.reason_code == "no_current_evidence"
    assert ingestion.counters.get("current_frame_waits", 0) == 0


def test_missing_frame_or_other_session_does_not_wait(race, ingestion):
    race.start()
    missing = uuid4()
    ingestion.wait_for_current_frame(missing)
    assert ingestion.counters.get("current_frame_waits", 0) == 0
    race.release.set()


def test_valid_session_with_no_frames_or_active_work_returns_immediately(race, ingestion, memory_store):
    memory_store.delete_frames(race.sid)
    answer = race.service().answer_question(race.ask())
    assert answer.uncertainty.reason_code == "no_evidence"
    assert ingestion.counters.get("current_frame_waits", 0) == 0


def test_recent_completed_frame_does_not_wait_for_new_work(race, ingestion, memory_store):
    fresh = race.old.model_copy(update={"captured_at": race.captured_at})
    memory_store.refresh_frame(fresh)
    race.start()
    answer = race.service().answer_question(race.ask())
    assert answer.uncertainty.reason_code != "no_current_evidence"
    assert ingestion.counters.get("current_frame_waits", 0) == 0


def test_rapid_questions_share_one_ingestion_without_reprocessing(race, ingestion, monkeypatch):
    pending = race.start()
    barrier = threading.Barrier(5)
    done = ingestion._sessions[race.sid].in_flight_done
    real_wait = done.wait
    def simultaneous_wait(timeout=None):
        barrier.wait(timeout=2)
        return real_wait(timeout)
    monkeypatch.setattr(done, "wait", simultaneous_wait)
    def ask():
        return race.service().answer_question(race.ask())
    answers = [race.pool.submit(ask) for _ in range(4)]
    try:
        barrier.wait(timeout=2)
    finally:
        race.release.set()
    new = pending.result(timeout=2)
    for job in answers:
        assert job.result(timeout=2).evidence_refs[0].frame_id == new.frame_id
    assert len(race.calls) == 1
    assert ingestion.counters["current_frame_waits"] == 4


def test_failed_processing_does_not_become_fresh_evidence(race, ingestion, monkeypatch):
    pending = race.start()
    def fail(image):
        raise RuntimeError("scripted detector failure")
    monkeypatch.setattr(ingestion._runtime.pipeline().detector, "detect", fail)
    answer_job = race.pool.submit(race.service().answer_question, race.ask())
    try:
        assert race.waiting.wait(1)
    finally:
        race.release.set()
    assert not pending.result(timeout=2).stored
    answer = answer_job.result(timeout=2)
    assert answer.uncertainty.level == "high"
    assert answer.uncertainty.reason_code == "no_current_evidence"


def test_history_does_not_wait_for_current_camera_work(race):
    race.start()
    def unexpected(sid):
        pytest.fail("History must not wait for current camera evidence")
    answer = race.service(callback=unexpected).answer_question(race.ask(question="What objects did you see earlier?"))
    assert answer.uncertainty.reason_code == "historical_evidence"


def test_dependency_wires_wait_to_question_service(race, memory_store):
    from app.api.deps import get_question_service
    called = []
    service = get_question_service(store=memory_store, vlm=GroundedTemplateProvider(),
        settings=Settings(_env_file=None), memory=None,
        ingestion=SimpleNamespace(wait_for_current_frame=lambda sid: called.append(sid)))
    service.answer_question(race.ask())
    assert called == [race.sid]
