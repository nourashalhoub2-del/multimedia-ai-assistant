"""Conservative image-occupancy warnings, not physical distance estimates."""
from datetime import timedelta
from uuid import uuid4

from app.schemas.evidence import ObjectDetection, BoundingBox
from app.services.alerts import AlertPolicy, ProactiveAlertService
from tests.test_proactive_alerts import Clock, _frame


def frame(clock, sid, *, large=False, confidence=0.9, age=0):
    evidence = _frame(sid).model_copy(update={'captured_at': clock()-timedelta(seconds=age)})
    box = BoundingBox(x_min=0.1,y_min=0.1,x_max=0.9 if large else 0.4,y_max=0.9 if large else 0.4)
    return evidence.model_copy(update={'detections':[ObjectDetection(label='chair',confidence=confidence,bbox=box)]})


def service(clock):
    return ProactiveAlertService(AlertPolicy(proximity_only=True),clock=clock)


def test_normal_large_and_first_frame_have_conservative_warning():
    clock, sid = Clock(), uuid4()
    alerts = service(clock)
    assert alerts.observe(frame(clock,sid)) == []
    event, = alerts.observe(frame(clock,sid,large=True))
    assert event.alert_type == 'proximity' and event.announce
    assert event.message == 'Large chair in camera view. Distance unknown.'
    assert event.spoken_message == 'Large chair in view. Distance unknown.'
    assert len(alerts.observe(frame(clock,uuid4(),large=True))) == 1


def test_continuous_or_duplicate_large_boxes_never_repeat_even_after_cooldown():
    clock, sid = Clock(), uuid4()
    alerts = service(clock)
    evidence = frame(clock,sid,large=True)
    assert len(alerts.observe(evidence)) == 1
    assert alerts.observe(evidence) == []
    clock.advance(25)
    assert alerts.observe(frame(clock,sid,large=True)) == []
    assert alerts.observe_door(frame(clock,sid,large=True)) == []  # semantic duplicate path
    assert len(alerts.list_alerts(sid)[0]) == 1


def test_rearm_and_cooldown_require_a_new_fresh_transition():
    clock, sid = Clock(), uuid4()
    alerts = service(clock)
    assert len(alerts.observe(frame(clock,sid,large=True))) == 1
    clock.advance(1)
    alerts.observe(frame(clock,sid))
    assert alerts.observe(frame(clock,sid,large=True)) == []
    clock.advance(20)
    assert alerts.observe(frame(clock,sid,large=True)) == []
    alerts.observe(frame(clock,sid))
    assert len(alerts.observe(frame(clock,sid,large=True))) == 1


def test_uncertain_stale_future_and_failed_detections_stay_silent():
    clock, sid = Clock(), uuid4()
    alerts = service(clock)
    for kwargs in [{'confidence':0.45},{'age':6},{'age':-1}]:
        assert alerts.observe(frame(clock,sid,large=True,**kwargs)) == []
    evidence = frame(clock,sid,large=True)
    failed = evidence.provenance.model_copy(update={
        'detection':evidence.provenance.detection.model_copy(update={'status':'failed'})})
    assert alerts.observe(evidence.model_copy(update={'provenance':failed})) == []
    assert alerts.list_alerts(sid)[0] == []


def test_disabled_session_and_isolation_and_end_cleanup():
    clock, sid, other = Clock(), uuid4(), uuid4()
    alerts = service(clock)
    alerts.set_enabled(sid,False)
    assert alerts.observe(frame(clock,sid,large=True)) == []
    alerts.set_enabled(sid,True)
    assert len(alerts.observe(frame(clock,sid,large=True))) == 1
    assert alerts.list_alerts(other)[0] == []
    assert alerts.list_alerts(sid,after_seq=1)[0] == []
    alerts.forget_session(sid)
    assert alerts.list_alerts(sid)[0] == []
