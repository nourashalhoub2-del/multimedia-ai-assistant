"""Round 2 (B4): a printed EXIT sign is spoken information, never "Wall ahead".

Synthetic evidence only; the timing (spoken sign within ~1-2 s) needs a phone test.
"""

from __future__ import annotations

import json
import logging
from uuid import uuid4

import pytest

from app.schemas.evidence import AnalysisRun, BoundingBox, ObjectDetection, OcrLine
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.livekit.frame_sampler import LiveKitFrameSampler, SamplerLimits
from tests.test_livekit_frame_sampler import _CapturingWorker, _live, _p
from tests.test_proactive_alerts import Clock, _frame

SHEET = BoundingBox(x_min=0.15, y_min=0.1, x_max=0.85, y_max=0.8)  # 49 % of the image


def evidence(clock, sid, *, wall=True, text=None, ocr="ok", provider="fake"):
    ev = _frame(sid).model_copy(update={"captured_at": clock()})
    issue = {"ok": None, "skipped": "cadence_5s", "pending": "analysis_pending"}[ocr]
    run = AnalysisRun(provider="none" if ocr == "pending" else provider,
                      status="ok" if ocr == "ok" else "skipped", issue=issue)
    return ev.model_copy(update={
        "detections": [ObjectDetection(label="wall", confidence=0.6, bbox=SHEET)] if wall else [],
        "ocr_lines": [OcrLine(text=text, confidence=0.93, bbox=SHEET)] if text else [],
        "provenance": ev.provenance.model_copy(update={"ocr": run}),
    })


def types(events):
    return sorted(e.alert_type for e in events if e.alert_type in ("wall", "sign"))


@pytest.mark.parametrize("text", ["EXIT", "exit", "خروج", "EMERGENCY EXIT"])
def test_sign_keyword_in_frame_suppresses_the_wall(text) -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = alerts.observe(evidence(clock, sid, text=text))
    assert types(events) == ["sign"]
    sign, = [e for e in events if e.alert_type == "sign"]
    assert sign.severity == "information" and sign.announce


def test_early_detection_pass_waits_for_ocr_then_reads_the_sign(caplog) -> None:
    caplog.set_level(logging.DEBUG, logger="app.services.alerts.service")
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    # Detection finished first: OCR still pending, so no wall yet.
    assert types(alerts.observe_detection(evidence(clock, sid, ocr="pending"))) == []
    # Same capture after OCR: the sign, still no wall.
    assert types(alerts.observe(evidence(clock, sid, text="EXIT"))) == ["sign"]
    traces = [json.loads(r.getMessage().split(" ", 1)[1]) for r in caplog.records
              if r.getMessage().startswith("proactive_alert_frame ")]
    assert [t["wall_gate"] for t in traces] == ["waiting_for_ocr", "suppressed_sign_in_frame"]


def test_recent_sign_suppresses_the_wall_on_frames_without_ocr() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    alerts.observe(evidence(clock, sid, text="EXIT"))
    for _ in range(3):
        clock.advance(1)
        assert types(alerts.observe(evidence(clock, sid, ocr="skipped"))) == []
        assert types(alerts.observe(evidence(clock, sid))) == []  # OCR ran but blurred: no text


def test_real_wall_still_warns_after_ocr_reads_nothing() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    assert types(alerts.observe_detection(evidence(clock, sid, ocr="pending"))) == []
    wall, = alerts.observe(evidence(clock, sid))
    assert (wall.alert_type, wall.severity) == ("wall", "warning")


def test_wall_is_never_held_back_long_when_ocr_does_not_run() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = []
    for _ in range(5):
        events += alerts.observe(evidence(clock, sid, ocr="skipped"))
        clock.advance(1)
    assert types(events) == ["wall"]


def test_without_ocr_configured_walls_are_immediate() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    events = alerts.observe(evidence(clock, sid, ocr="skipped", provider="none"))
    assert types(events) == ["wall"]


def test_wall_like_box_or_sign_boosts_ocr_for_a_few_seconds() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    assert not alerts.wants_ocr(sid)
    alerts.observe_detection(evidence(clock, sid, ocr="pending"))
    assert alerts.wants_ocr(sid)
    clock.advance(7)
    assert not alerts.wants_ocr(sid)
    alerts.observe(evidence(clock, sid, wall=False, text="EXIT"))
    assert alerts.wants_ocr(sid)
    alerts.set_enabled(sid, False)
    assert not alerts.wants_ocr(sid)


def test_ocr_boost_is_a_short_burst_not_permanent() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    # The same sign stays in view: one burst, then the normal cadence.
    alerts.observe(evidence(clock, sid, wall=False, text="EXIT"))
    assert alerts.wants_ocr(sid)
    for _ in range(7):
        clock.advance(1)
        alerts.observe(evidence(clock, sid, wall=False, text="EXIT"))
    assert not alerts.wants_ocr(sid)
    # A new sign starts a new burst.
    alerts.observe(evidence(clock, sid, wall=False, text="STOP"))
    assert alerts.wants_ocr(sid)


def test_plain_wall_stops_boosting_after_two_empty_ocr_passes() -> None:
    clock, sid = Clock(), uuid4()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock)
    alerts.observe_detection(evidence(clock, sid, ocr="pending"))
    assert alerts.wants_ocr(sid)
    for _ in range(2):  # OCR read the wall twice and found no text
        clock.advance(1)
        alerts.observe(evidence(clock, sid))
    clock.advance(7)
    alerts.observe(evidence(clock, sid))
    assert not alerts.wants_ocr(sid)


def test_sampler_reads_every_frame_while_ocr_is_boosted(sampler_stack) -> None:
    original, _detector, mono, session_registry, fake_clock = sampler_stack
    boosted = {"on": False}
    ingestion = original._ingestion
    ingestion.wants_ocr = lambda _sid: boosted["on"]  # type: ignore[method-assign]
    worker = _CapturingWorker()
    sampler = LiveKitFrameSampler(
        registry=session_registry, ingestion=ingestion,
        limits=SamplerLimits(sample_interval_ms=1000, queue_max=1, ocr_interval_ms=5000),
        ingest_worker=worker, clock=fake_clock, monotonic=mono,  # type: ignore[arg-type]
    )
    _, room, identity = _live(session_registry)
    sub = sampler.bind_subscription(room, identity)
    colors = iter([(i, i + 1, i + 2) for i in range(10, 200, 10)])

    def step():
        sampler.on_video_frame(sub, _p(fake_clock, color=next(colors)))
        sampler._on_worker_complete(worker.jobs[-1], True)
        mono.advance(1.0)
        return worker.jobs[-1].run_ocr

    assert step() is True          # first frame always reads text
    assert step() is False         # normal 5 s cadence
    boosted["on"] = True
    assert [step() for _ in range(3)] == [True, True, True]
    boosted["on"] = False
    assert step() is False


def test_ingestion_hint_is_safe_without_alerts(sampler_stack) -> None:
    sampler, *_ = sampler_stack
    assert sampler._ingestion.wants_ocr(uuid4()) is False


from tests.test_livekit_frame_sampler import detector, sampler_stack  # noqa: E402,F401 - shared fixtures
