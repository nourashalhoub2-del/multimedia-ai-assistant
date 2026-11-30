"""Detection flicker may reuse recent question evidence, never emit a door warning."""
from uuid import uuid4

import pytest
from PIL import Image

from app.config import Settings
from app.schemas.evidence import BoundingBox
from app.schemas.questions import QuestionCreate
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.questions.question_service import QuestionService
from tests.test_physical_warnings import frame
from tests.test_proactive_alerts import Clock
from tests.test_warning_retest import CropEncoder


@pytest.mark.parametrize("language,question", [("en", "is the door open or closed"), ("ar", "هل الباب مغلق")])
@pytest.mark.parametrize("age", [2.9, 3.0, 3.01])
def test_recent_candidate_survives_missing_box_without_new_door_warning(memory_store, language, question, age):
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(detector_closed_door_min_confidence=.2),
        clock=clock, clip_text_encoder=CropEncoder())
    source = frame(clock, "door", confidence=.31)
    image = Image.new("RGB", (10,10), (0,255,0))
    alerts.observe(source, preview_rgb=(image.tobytes(),10,10))
    memory_store.add_frame(source)
    clock.advance(age)
    missing = frame(clock)
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(missing))
    service = QuestionService(store=memory_store, vlm=None, clock=clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="grounded", ARABIC_ANSWER_DRAFT_ENABLED=True),
        current_frames=lambda sid: [missing], door_assessment=alerts.door_assessment)
    answer = service.answer_question(QuestionCreate(session_id=source.session_id, question_text=question, language=language))
    if age <= 3:
        assert answer.answer_text.startswith("يبدو أن الباب مفتوح." if language == "ar" else "The door looks open.")
        assert answer.evidence_refs[0].captured_at == source.captured_at
    else:
        assert answer.answer_text == ("لا أرى باباً الآن." if language == "ar" else "I don't see a door right now.")
        assert not answer.evidence_refs


def test_crop_state_is_scoped_to_position_session_and_lifecycle():
    clock = Clock()
    alerts = ProactiveAlertService(clock=clock, clip_text_encoder=CropEncoder())
    source = frame(clock, "door", width=.1, height=.4)
    image = Image.new("RGB", (10,10), (0,255,0))
    assert not any(e.alert_type == "closed_door" for e in alerts.observe(source, preview_rgb=(image.tobytes(),10,10)))
    box = source.detections[0].bbox
    assert alerts.door_assessment(source.session_id, source.captured_at, box).state == "open"
    assert alerts.door_assessment(uuid4(), source.captured_at, box).state == "unsure"
    moved = BoundingBox(x_min=.7,y_min=0,x_max=.8,y_max=.4)
    assert alerts.door_assessment(source.session_id, source.captured_at, moved).state == "unsure"
    alerts.forget_session(source.session_id)
    assert alerts.door_assessment(source.session_id, source.captured_at, box).state == "unsure"
