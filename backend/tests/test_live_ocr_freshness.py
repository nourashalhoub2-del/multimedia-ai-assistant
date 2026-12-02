"""Controlled live OCR timing/concurrency, using synthetic frames and fake OCR."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID, uuid4

import pytest

from app.schemas.evidence import AnalysisRun, OcrLine
from app.schemas.vlm import EvidenceFrame
from app.services.grounding.evidence import select_evidence
from app.services.vision.pipeline import InferenceExecutor, StepTimeout, VisionResult
from tests.test_frame_ingestion_api import (  # noqa: F401
    detector, frame_client, ingestion, monotonic, png, send, start,
)


def seed(client, ingestion, clock):
    sid, _ = start(client)
    sid = UUID(sid)
    outcome = ingestion.ingest(session_id=sid, image_bytes=png(), content_type="image/png",
                               captured_at=clock(), run_ocr=False)
    return sid, outcome.evidence


def line(text="EXIT"):
    from app.schemas.evidence import BoundingBox
    return OcrLine(text=text, confidence=0.99,
                   bbox=BoundingBox(x_min=0, y_min=0, x_max=0.5, y_max=0.5))


@pytest.mark.parametrize("text", ["EXIT", "خروج"])
def test_on_demand_ocr_publishes_sign_alerts_after_cadence_skip(frame_client, ingestion, fake_clock, text):
    from app.services.alerts import AlertPolicy, ProactiveAlertService
    ingestion._alerts = ProactiveAlertService(AlertPolicy(), clock=fake_clock)
    sid, original = seed(frame_client, ingestion, fake_clock)
    assert original.provenance.ocr.status == "skipped"
    ingestion._runtime.pipeline().read_text = lambda image, **_: ([line(text)], AnalysisRun(provider="fake", status="ok"))
    assert ingestion.read_latest_text(sid).lines[0].text == text
    events = ingestion._alerts.list_alerts(sid)[0]
    signs = [event for event in events if event.alert_type == "sign"]
    assert len(signs) == 1 and signs[0].value == text and signs[0].frame_id == original.frame_id
    ingestion.read_latest_text(sid)
    assert len([e for e in ingestion._alerts.list_alerts(sid)[0] if e.alert_type == "sign"]) == 1


def test_progressive_detection_publishes_door_before_ocr(frame_client, ingestion, fake_clock):
    from app.schemas.evidence import ObjectDetection
    from app.services.alerts import AlertPolicy, ProactiveAlertService
    ingestion._alerts = ProactiveAlertService(AlertPolicy(door_min_area=0.25), clock=fake_clock)
    sid, original = seed(frame_client, ingestion, fake_clock)
    evidence = original.model_copy(update={"frame_id": uuid4(), "detections": [
        ObjectDetection(label="door", confidence=0.43, bbox=line().bbox)]})
    ingestion._publish_current(sid, VisionResult("partial", evidence, preview_rgb=(bytes(64*48*3), 64, 48)))
    assert [e.spoken_message for e in ingestion._alerts.list_alerts(sid)[0]] == ["Door ahead."]


@pytest.mark.parametrize("text,expected", [("FXIT", "EXIT"), ("خُـرُوج", "خروج"), ("WC", "WC")])
def test_explicit_ocr_alert_uses_sign_confidence_before_read_text_filter(
    frame_client, ingestion, fake_clock, text, expected,
):
    from app.services.alerts import AlertPolicy, ProactiveAlertService
    ingestion._alerts = ProactiveAlertService(AlertPolicy(), clock=fake_clock)
    sid, _ = seed(frame_client, ingestion, fake_clock)
    ingestion._runtime.pipeline().read_text = lambda image, **_: (
        [line(text).model_copy(update={"confidence": .5})], AnalysisRun(provider="fake", status="ok"))
    ingestion.read_latest_text(sid)
    signs = [e for e in ingestion._alerts.list_alerts(sid)[0] if e.alert_type == "sign"]
    assert [e.value for e in signs] == [expected]


@pytest.mark.parametrize("text", ["EXIT", "خروج"])
@pytest.mark.parametrize("delay", [0, 7, 19])
def test_ocr_completion_never_redates_capture(frame_client, ingestion, fake_clock, text, delay):
    sid, original = seed(frame_client, ingestion, fake_clock)
    def read(image, **_):
        fake_clock.advance(delay)
        return [line(text)], AnalysisRun(provider="fake", status="ok")
    ingestion._runtime.pipeline().read_text = read
    outcome = ingestion.read_latest_text(sid)
    assert outcome.captured_at == original.captured_at
    assert outcome.processed_at == fake_clock()
    assert [l.text for l in outcome.lines] == ([text] if delay <= 15 else [])
    if delay > 15:
        assert outcome.reason_code == "ocr_expired"


@pytest.mark.parametrize("text", ["EXIT", "خروج"])
def test_old_empty_reading_never_answers_for_the_current_view(
    frame_client, ingestion, fake_clock, monotonic, text,
):
    """Phone log: Read text said "no text" from a 9-10 s old empty OCR result
    while the camera already pointed at a sign. Old results are not reused."""
    sid, _ = seed(frame_client, ingestion, fake_clock)
    ingestion._runtime.pipeline().read_text = lambda image, **_: ([], AnalysisRun(provider="fake", status="ok"))
    assert ingestion.read_latest_text(sid).reason_code == "no_readable_text"
    fake_clock.advance(9)
    monotonic.t += 9
    newer = ingestion.ingest(session_id=sid, image_bytes=png((20, 50, 80)), content_type="image/png",
                             captured_at=fake_clock(), run_ocr=False)
    assert newer.stored
    calls = []
    def read(image, **_):
        calls.append(1)
        return [line(text)], AnalysisRun(provider="fake", status="ok")
    ingestion._runtime.pipeline().read_text = read
    outcome = ingestion.read_latest_text(sid)
    assert [l.text for l in outcome.lines] == [text] and calls == [1]
    assert outcome.captured_at == fake_clock()


def test_stale_frame_is_not_reprocessed(frame_client, ingestion, fake_clock):
    sid, _ = seed(frame_client, ingestion, fake_clock)
    fake_clock.advance(16)
    ingestion._runtime.pipeline().read_text = lambda image, **_: pytest.fail("Old image must not be OCR'd again")
    outcome = ingestion.read_latest_text(sid)
    assert not outcome.lines and outcome.reason_code == "no_current_frame"


def test_empty_ocr_is_explicit_and_not_repeated(frame_client, ingestion, fake_clock):
    sid, _ = seed(frame_client, ingestion, fake_clock)
    calls = []
    def read(image, **_):
        calls.append(1)
        return [], AnalysisRun(provider="fake", status="ok")
    ingestion._runtime.pipeline().read_text = read
    assert ingestion.read_latest_text(sid).reason_code == "no_readable_text"
    assert ingestion.read_latest_text(sid).reason_code == "no_readable_text"
    assert len(calls) == 1


@pytest.mark.parametrize("text", ["EXIT", "خروج"])
def test_explicit_read_reuses_background_ocr_instead_of_queueing_another(
    frame_client, ingestion, fake_clock, monkeypatch, text,
):
    sid, original = seed(frame_client, ingestion, fake_clock)
    state = ingestion._sessions[sid]
    state.in_flight = state.in_flight_ocr = True
    state.in_flight_captured_at = original.captured_at
    state.ocr_done = threading.Event()
    entered = threading.Event()
    real_read = ingestion._read_latest_text_once
    def read_once(*args, **kwargs):
        result = real_read(*args, **kwargs)
        entered.set()
        return result
    monkeypatch.setattr(ingestion, "_read_latest_text_once", read_once)
    ingestion._runtime.pipeline().read_text = lambda image, **_: pytest.fail("duplicate OCR inference")
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(ingestion.read_latest_text, sid)
        assert entered.wait(1)
        evidence = original.model_copy(update={"ocr_lines": [line(text)],
            "provenance": original.provenance.model_copy(update={
                "ocr": AnalysisRun(provider="fake", status="ok")})})
        ingestion._publish_current(sid, VisionResult("partial", evidence,
            preview_rgb=(bytes(64*48*3), 64, 48)))
        result = pending.result(timeout=2)
    state.in_flight = False
    assert [item.text for item in result.lines] == [text]
    assert result.captured_at == original.captured_at


@pytest.mark.parametrize("text", ["EXIT", "مخرج"])
def test_stuck_background_ocr_never_leaves_read_text_busy(frame_client, ingestion, fake_clock, text):
    """Read text used to answer "still reading" forever while background OCR ran.

    Now it waits a bounded time for that OCR, then reads the newest frame itself
    within the same overall budget and returns the text.
    """
    from app.services.vision.ingestion import READ_TEXT_BUDGET_SECONDS, READ_TEXT_REUSE_WAIT_SECONDS
    sid, original = seed(frame_client, ingestion, fake_clock)
    waits, budgets = [], []
    class StillRunning:
        def wait(self, *, timeout):
            waits.append(timeout)
            return False
    state = ingestion._sessions[sid]
    state.in_flight = state.in_flight_ocr = True
    state.ocr_done = StillRunning()
    def read(image, *, timeout_seconds=None):
        budgets.append(timeout_seconds)
        return [line(text)], AnalysisRun(provider="fake", status="ok")
    ingestion._runtime.pipeline().read_text = read
    result = ingestion.read_latest_text(sid)
    state.in_flight = state.in_flight_ocr = False
    assert [item.text for item in result.lines] == [text] and result.reason_code is None
    assert len(waits) == 1 and waits[0] <= READ_TEXT_REUSE_WAIT_SECONDS
    assert len(budgets) == 1 and 0 < budgets[0] <= READ_TEXT_BUDGET_SECONDS


def test_slow_refresh_is_single_flight_and_new_ingestion_can_finish(
    frame_client, ingestion, fake_clock, monotonic, memory_store,
):
    sid, original = seed(frame_client, ingestion, fake_clock)
    entered, release = threading.Event(), threading.Event()
    def read(image, **_):
        entered.set()
        assert release.wait(2)
        return [line()], AnalysisRun(provider="fake", status="ok")
    ingestion._runtime.pipeline().read_text = read
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(ingestion.read_latest_text, sid)
        try:
            assert entered.wait(1)
            assert ingestion.read_latest_text(sid).reason_code == "ocr_busy"
            fake_clock.advance(1)
            monotonic.t += 1
            newer = ingestion.ingest(session_id=sid, image_bytes=png((20, 50, 80)),
                content_type="image/png", captured_at=fake_clock(), run_ocr=False)
            assert newer.stored
        finally:
            release.set()
        result = pending.result(timeout=2)
    assert result.frame_id == original.frame_id
    frames = [EvidenceFrame.from_frame_evidence(f) for f in memory_store.list_recent_frame_evidence(sid)]
    chosen = select_evidence(frames, intent="read_text", now=fake_clock())
    assert chosen.current[0].frame_id == original.frame_id
    assert chosen.current[0].ocr_lines[0].text == "EXIT"


def test_near_duplicate_refresh_does_not_promote_old_ocr(frame_client, ingestion, fake_clock, memory_store):
    sid, original = seed(frame_client, ingestion, fake_clock)
    original = original.model_copy(update={"ocr_lines": [line("OLD")]})
    memory_store.refresh_frame(original)
    fake_clock.advance(1)
    current = original.model_copy(update={"captured_at": fake_clock(), "ocr_lines": []})
    preview = (bytes([20] * (64 * 48 * 3)), 64, 48)
    ingestion._refresh_near_duplicate(sid, original, VisionResult("complete", current, preview_rgb=preview))
    refreshed = memory_store.list_recent_frame_evidence(sid)[0]
    assert refreshed.captured_at == current.captured_at and refreshed.ocr_lines == []
    assert ingestion._vlm_frame_cache.get(sid, original.frame_id).rgb == preview[0]


def test_late_ocr_cannot_overwrite_a_newer_near_duplicate(
    frame_client, ingestion, fake_clock, memory_store,
):
    sid, original = seed(frame_client, ingestion, fake_clock)
    def read(image, **_):
        fake_clock.advance(1)
        newer = original.model_copy(update={"captured_at": fake_clock(), "ocr_lines": []})
        ingestion._refresh_near_duplicate(sid, original, VisionResult("complete", newer))
        return [line("OLD")], AnalysisRun(provider="fake", status="ok")
    ingestion._runtime.pipeline().read_text = read
    result = ingestion.read_latest_text(sid)
    # Same scene: the user hears the text read at the tap (phone log: a steady
    # view was answered "frame changed" after every slow read)...
    assert [l.text for l in result.lines] == ["OLD"] and result.reason_code is None
    assert result.captured_at == original.captured_at and not result.refreshed
    # ...but the late OCR is never stored over the newer near-duplicate.
    latest = memory_store.list_recent_frame_evidence(sid)[0]
    assert latest.captured_at == fake_clock() and latest.ocr_lines == []


def test_refresh_rechecks_consent_before_persisting(
    frame_client, ingestion, fake_clock, memory_store, monkeypatch,
):
    from app.core.exceptions import ForbiddenError
    sid, original = seed(frame_client, ingestion, fake_clock)
    real_check = ingestion._require_camera_consent
    checks = []
    def check(session_id):
        checks.append(1)
        if len(checks) > 1:
            raise ForbiddenError("Consent withdrawn", error="consent_withdrawn")
        return real_check(session_id)
    monkeypatch.setattr(ingestion, "_require_camera_consent", check)
    with pytest.raises(ForbiddenError):
        ingestion.read_latest_text(sid)
    assert memory_store.list_recent_frame_evidence(sid)[0].ocr_lines == original.ocr_lines


def test_new_empty_ocr_supersedes_older_text(fake_clock):
    from tests.test_question_specific_answers import frame
    newest = frame(1, ocr_lines=[])
    older = frame(2, ocr_lines=[line("OLD")])
    newest = newest.model_copy(update={"captured_at": fake_clock(), "ocr_status": "ok"})
    older = older.model_copy(update={"captured_at": fake_clock() - timedelta(seconds=1), "ocr_status": "ok"})
    chosen = select_evidence([newest, older], intent="read_text", now=fake_clock())
    assert chosen.current == [newest] and not chosen.current[0].ocr_lines


def test_timed_out_executor_does_not_accumulate_work():
    executor = InferenceExecutor(max_workers=1)
    entered, release = threading.Event(), threading.Event()
    def slow():
        entered.set()
        release.wait(2)
    try:
        with pytest.raises(StepTimeout):
            executor.run(slow, timeout=0.02)
        assert entered.wait(1)
        with pytest.raises(StepTimeout):
            executor.run(lambda: pytest.fail("Saturated work must not run"), timeout=1)
        release.set()
        executor._pool.submit(lambda: None).result(timeout=2)
        assert executor.run(lambda: "ready", timeout=1) == "ready"
    finally:
        release.set()
        executor.shutdown()


@pytest.mark.parametrize('text', ['Room 204', 'الغرفة ٢٠٤'])
def test_explicit_preview_read_is_persisted_and_survives_pipeline_completion(
    frame_client, ingestion, fake_clock, memory_store, text,
):
    from app.schemas.questions import QuestionCreate
    from app.services.questions.historical_text import answer_historical_text
    sid, original = seed(frame_client, ingestion, fake_clock)
    memory_store.delete_frames(sid)
    ingestion._memory.delete_session(sid)  # Only the progressive ephemeral preview remains.
    ingestion._runtime.pipeline().read_text = lambda image, **_: ([line(text)], AnalysisRun(provider='fake', status='ok'))
    outcome = ingestion.read_latest_text(sid)
    assert [item.text for item in outcome.lines] == [text]
    assert ingestion._memory.fetch_observations(sid, [original.frame_id])[0].ocr_lines[0].text == text
    assert memory_store.list_recent_frame_evidence(sid)[0].captured_at == original.captured_at
    # Final pipeline result for exactly these pixels still says cadence-skipped.
    result = VisionResult('complete', original, preview_rgb=(bytes(64*48*3), 64, 48))
    ingestion._publish_current(sid, result)
    assert ingestion._store_if_still_consented(sid, result)
    saved = ingestion._memory.fetch_observations(sid, [original.frame_id])[0]
    assert saved.ocr_lines[0].text == text and saved.provenance.ocr.status == 'ok'
    fake_clock.advance(5)
    body = QuestionCreate(session_id=sid, question_text='What text did you read before?', language='en')
    answer = answer_historical_text(body, ingestion._memory, fake_clock())
    assert answer.evidence_refs[0].captured_at == original.captured_at
    assert text in answer.answer_text
    fake_clock.advance(175)
    assert not answer_historical_text(body, ingestion._memory, fake_clock()).evidence_refs


@pytest.mark.parametrize('status,text', [('skipped', ''), ('ok', ''), ('ok', 'Room 205'), ('failed', '')])
def test_new_capture_cannot_erase_retained_ocr(frame_client, ingestion, fake_clock, status, text):
    sid, original = seed(frame_client, ingestion, fake_clock)
    prior = original.model_copy(deep=True)
    prior.ocr_lines = [line('Room 204')]
    prior.provenance.ocr = AnalysisRun(provider='fake', status='ok')
    fake_clock.advance(1)
    newer = original.model_copy(deep=True)
    newer.captured_at = fake_clock()
    newer.ocr_lines = [line(text)] if text else []
    newer.provenance.ocr = AnalysisRun(provider='fake', status=status)
    assert not ingestion._can_refresh_duplicate(prior, newer)
    retained = ingestion._retain_same_capture_ocr(newer, prior)
    assert retained.ocr_lines == newer.ocr_lines  # Never copy old text to new pixels.
