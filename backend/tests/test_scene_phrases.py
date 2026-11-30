import pytest
from uuid import uuid4

from app.schemas.vlm import QuestionContext
from app.services.grounding.intent import classify_with_target
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.test_recent_sharpness import evidence
from tests.test_proactive_alerts import Clock


@pytest.mark.parametrize("language,question", [
    ("en", "what is in front of me"), ("en", "what is in the front of me"), ("en", "what's in front"),
    ("en", "what do you see"), ("en", "describe what you see"), ("en", "describe what you'll see"),
    ("en", "what is around me"), ("ar", "شو قدامي"), ("ar", "ماذا أمامي"),
    ("ar", "ماذا ترى"), ("ar", "صف ما تراه"),
])
def test_scene_variants_route_without_unknown_intent_prefix(language, question):
    assert classify_with_target(question, {"chair"}) == ("scene", None)
    clock = Clock()
    response = GroundedTemplateProvider(clock=clock).generate_answer(QuestionContext(
        session_id=uuid4(), question_text=question, language=language, evidence_frames=[evidence(clock)]))
    assert response.uncertainty.reason_code != "intent_unclear"
    assert ("chair" if language == "en" else "كرسي") in response.answer_text
