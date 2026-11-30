"""Detection flicker may reuse recent question evidence, never emit a door warning."""
from uuid import uuid4

import pytest
from PIL import Image
from tests.fixtures.door_crops import door_image

from app.config import Settings
from app.schemas.evidence import BoundingBox
from app.schemas.questions import QuestionCreate
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.questions.question_service import QuestionService
from tests.test_physical_warnings import frame
from tests.test_proactive_alerts import Clock
from tests.test_warning_retest import CropEncoder


@pytest.mark.parametrize("language,question", [("en", "is the door open or closed"), ("ar", "هل الباب مغلق")])
@pytest.mark.parametrize("age", [2.9, 3.0, 4.9, 5.0, 5.01])
def test_recent_candidate_survives_missing_box_without_new_door_warning(memory_store, language, question, age):
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(detector_closed_door_min_confidence=.2),
        clock=clock, clip_text_encoder=CropEncoder())
    source = frame(clock, "door", confidence=.31)
    image = door_image((0,255,0))
    alerts.observe(source, preview_rgb=(image.tobytes(),10,10))
    memory_store.add_frame(source)
    clock.advance(age)
    missing = frame(clock)
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(missing))
    service = QuestionService(store=memory_store, vlm=None, clock=clock,
        settings=Settings(_env_file=None, VISION_DETECTOR_CLASS_MIN_CONFIDENCE="door:0.2,closed door:0.2,open door:0.2", VLM_PROVIDER="grounded", ARABIC_ANSWER_DRAFT_ENABLED=True),
        current_frames=lambda sid: [missing], door_assessment=alerts.door_assessment)
    answer = service.answer_question(QuestionCreate(session_id=source.session_id, question_text=question, language=language))
    if age <= 3:
        assert answer.answer_text.startswith("يبدو أن الباب مفتوح." if language == "ar" else "The door looks open.")
        assert answer.evidence_refs[0].captured_at == source.captured_at
    elif age <= 5:
        assert "can't tell" in answer.answer_text if language == "en" else "لا أستطيع" in answer.answer_text
        assert answer.evidence_refs[0].captured_at == source.captured_at
    else:
        assert answer.answer_text == ("لا أرى باباً الآن." if language == "ar" else "I don't see a door right now.")
        assert not answer.evidence_refs


def test_crop_state_is_scoped_to_position_session_and_lifecycle():
    clock = Clock()
    alerts = ProactiveAlertService(clock=clock, clip_text_encoder=CropEncoder())
    source = frame(clock, "door", width=.1, height=.4)
    image = door_image((0,255,0), box=(0,0,.1,.4))
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(source, preview_rgb=(image.tobytes(),10,10)))
    box = source.detections[0].bbox
    assert alerts.door_assessment(source.session_id, source.captured_at, box).state == "open"
    assert alerts.door_assessment(uuid4(), source.captured_at, box).state == "unsure"
    moved = BoundingBox(x_min=.7,y_min=0,x_max=.8,y_max=.4)
    assert alerts.door_assessment(source.session_id, source.captured_at, moved).state == "unsure"
    alerts.forget_session(source.session_id)
    assert alerts.door_assessment(source.session_id, source.captured_at, box).state == "unsure"


@pytest.mark.parametrize("label", ["door", "closed door", "open door"])
@pytest.mark.parametrize("confidence,found", [(.41, True), (.38, True), (.2, True), (.199, False)])
@pytest.mark.parametrize("reuse_id", [False, True])
def test_overlay_analysis_survives_rgb_eviction_and_newer_empty_store(memory_store, label, confidence, found, reuse_id):
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    clock = Clock()
    cache = EphemeralVlmFrameCache(max_frames_per_session=1)
    source = frame(clock, label, confidence=confidence)
    # Progressive detection is ready while OCR/embedding are still skipped.
    source = source.model_copy(update={"provenance": source.provenance.model_copy(update={
        "ocr": source.provenance.ocr.model_copy(update={"status": "skipped"}),
        "embedding": source.provenance.ocr.model_copy(update={"status": "skipped"}),
    })})
    cache.put(source.session_id, source.frame_id, bytes(12), 2, 2, evidence=source)
    for _ in range(25):
        clock.advance(.1)
        empty = frame(clock)
        if reuse_id:
            empty = empty.model_copy(update={"frame_id": source.frame_id})
        cache.put(empty.session_id, empty.frame_id, bytes(12), 2, 2, evidence=empty)
    memory_store.add_frame(empty)
    service = QuestionService(store=memory_store, vlm=None, clock=clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="grounded",
            VISION_DETECTOR_CLASS_MIN_CONFIDENCE=f"{label}:0.2"),
        current_frames=lambda sid: cache.current_evidence(sid),
        recent_door_frames=lambda sid: cache.recent_analysed(sid))
    answer = service.answer_question(QuestionCreate(session_id=source.session_id,
        question_text="is the door open or closed", language="en"))
    assert bool(answer.evidence_refs) == found
    if found:
        assert answer.evidence_refs[0].frame_id == source.frame_id
        assert "can't tell" in answer.answer_text
    cache.forget_session(source.session_id)
    assert cache.recent_analysed(source.session_id) == []
