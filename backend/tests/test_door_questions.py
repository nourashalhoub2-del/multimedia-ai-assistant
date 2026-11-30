"""Synthetic crops exercise the actual warning scorer and question route together."""
from datetime import timedelta
from uuid import uuid4

import pytest
from PIL import Image
from tests.fixtures.door_crops import door_image

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.grounding.intent import classify_with_target
from app.services.questions.question_service import QuestionService
from tests.test_physical_warnings import frame
from tests.test_proactive_alerts import Clock
from tests.test_warning_retest import CropEncoder


@pytest.mark.parametrize("question", ["is the door open", "is the door closed", "is the door open or closed",
    "is the door shut", "is there a door", "هل الباب مفتوح", "هل الباب مغلق", "هل الباب مسكر",
    "الباب مفتوح أو مسكر", "في باب", "هل يوجد باب",
    "It's the door closed or open.", "with the door closed or open.",
    "is the door closed on open.", "was that door opened and closed", "door locked",
    "are those door close", "هيدا باب مسكر ولا مفتوح", "باب مقفل", "الباب مُغلق", "مع الباب مفتوح"])
def test_intent(question):
    assert classify_with_target(question, ["door"]) == ("door_state", None)


@pytest.mark.parametrize("language,question", [("en", "Is the door open?"), ("ar", "هل الباب مفتوح")])
@pytest.mark.parametrize("label", ["door", "open door", "closed door"])
@pytest.mark.parametrize("blurry", [False, True])
@pytest.mark.parametrize("color,state", [((255,0,0), "closed"), ((0,255,0), "open"),
    ((184,178,0), "unsure"), (None, "unsure")])
def test_door_question_uses_warning_crop_state(memory_store, language, question, label, blurry, color, state):
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(detector_closed_door_min_confidence=.2),
        clock=clock, clip_text_encoder=CropEncoder() if color else None)
    source = frame(clock, label, confidence=.31)
    source = source.model_copy(update={"provenance": source.provenance.model_copy(
        update={"quality_issues": ["image_blurry"] if blurry else []})})
    image = door_image(color or (0,0,0))
    alerts.observe(source, preview_rgb=(image.tobytes(),10,10))
    class Provider:
        def generate_answer(self, context):
            pytest.fail("door question reached generation")
    service = QuestionService(store=memory_store, vlm=Provider(), clock=clock,
        settings=Settings(_env_file=None, VISION_DETECTOR_CLASS_MIN_CONFIDENCE="door:0.2,closed door:0.2,open door:0.2", ARABIC_ANSWER_DRAFT_ENABLED=True, VLM_PROVIDER="grounded"), current_frames=lambda sid: [source],
        door_assessment=alerts.door_assessment)
    result = service.answer_question(QuestionCreate(session_id=source.session_id, question_text=question, language=language))
    phrases = {"closed": ("The door looks closed.", "يبدو أن الباب مغلق."),
        "open": ("The door looks open.", "يبدو أن الباب مفتوح."),
        "unsure": ("I can see a door, but I can't tell if it is open or closed.",
                   "أرى باباً، لكن لا أستطيع معرفة إن كان مفتوحاً أم مغلقاً.")}
    assert result.answer_text.startswith(phrases[state][language == "ar"])
    assert ("الصورة غير واضحة قليلاً." if language == "ar" else "The image is a bit blurry.") in result.answer_text if blurry else True
    assert ("على اليسار" if language == "ar" else "on the left") in result.answer_text
    assert result.evidence_refs[0].frame_id == source.frame_id


@pytest.mark.parametrize("language,question,expected", [("en", "is there a door", "I don't see a door right now."),
    ("ar", "في باب", "لا أرى باباً الآن.")])
@pytest.mark.parametrize("age", [None, 5.01])
def test_no_recent_door(memory_store, language, question, expected, age):
    clock = Clock()
    source = frame(clock, "door")
    if age:
        source = source.model_copy(update={"captured_at": clock()-timedelta(seconds=age)})
    service = QuestionService(store=memory_store, vlm=None, clock=clock, settings=Settings(_env_file=None, VISION_DETECTOR_CLASS_MIN_CONFIDENCE="door:0.2,closed door:0.2,open door:0.2", ARABIC_ANSWER_DRAFT_ENABLED=True, VLM_PROVIDER="grounded"),
        current_frames=lambda sid: [source] if age else [])
    result = service.answer_question(QuestionCreate(session_id=source.session_id, question_text=question, language=language))
    assert result.answer_text == expected
    assert not result.evidence_refs
