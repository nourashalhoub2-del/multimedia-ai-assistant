"""Grounded Arabic fixture validation; not native-speaker or phone certification."""

import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.config import Settings, get_settings
from app.schemas.evidence import OcrLine
from app.schemas.vlm import QuestionContext
from app.services.questions.answer_language_policy import answer_language_certification, supported_answer_languages
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.test_question_specific_answers import det, frame
from tests.test_voice_questions import post, start, voice  # noqa: F401

NOW = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize("provider", ["grounded", "local_smol"])
@pytest.mark.parametrize("question, frames, expected, level", [
    ("ماذا ترى أمامي؟", [frame(1, det("bottle"), det("laptop"))], ["زجاجة", "حاسوب محمول"], None),
    ("هل توجد زجاجة؟", [frame(1, det("bottle"))], ["نعم", "زجاجة"], None),
    ("هل توجد زجاجة؟", [frame(1, det("chair"))], ["لا أرى أي زجاجة", "قد يخطئ"], "medium"),
    ("ماذا ترى أمامي؟", [frame(1, det("bottle", confidence=0.4))], ["زجاجة", "دقيقة تماماً"], "medium"),
    ("اقرأ اللافتة", [frame(1, ocr_lines=[OcrLine(text="مخرج الطوارئ", confidence=0.95,
                                                bbox=det("sign").bbox)])], ["النص المكتوب", "مخرج الطوارئ"], None),
    ("ماذا رأيت سابقاً؟", [frame(1, det("laptop")), frame(60, det("bottle"))], ["رأيت سابقاً", "زجاجة"], "medium"),
    ("ماذا ترى أمامي؟", [], ["لم تصلني", "الكاميرا"], "high"),
    ("اقرأ اللافتة", [frame(1, quality_issues=["image_blurry"])], ["لا أستطيع", "غير واضحة"], "high"),
    ("ماذا ترى أمامي؟", [frame(60, det("bottle"))], ["ليس لدي", "حديث"], "high"),
])
def test_arabic_text_is_grounded(provider, question, frames, expected, level):
    def unexpected(*args, **kwargs):
        pytest.fail("Draft Arabic must not invoke free-form SmolVLM generation")

    vlm = (GroundedTemplateProvider(clock=lambda: NOW) if provider == "grounded" else
           SmolVlmProvider(Path("unused"), clock=lambda: NOW, inferencer=unexpected, grounded_arabic=True))
    answer = vlm.generate_answer(QuestionContext(session_id=uuid4(), language="ar",
                                                question_text=question, evidence_frames=frames))
    assert answer.language == "ar"
    assert re.search(r"[\u0621-\u064a]", answer.answer_text)
    assert not re.search(r"[A-Za-z]", answer.answer_text)
    assert all(word in answer.answer_text for word in expected)
    if "سابقاً" in question:
        assert "حاسوب" not in answer.answer_text
        assert [r.frame_id for r in answer.evidence_refs] == [frames[1].frame_id]
    if level:
        assert answer.uncertainty.level == level


@pytest.mark.parametrize("provider", ["mock", "grounded", "local_smol", "local_llm"])
def test_draft_opt_in_does_not_certify(provider):
    settings = Settings(_env_file=None, VLM_PROVIDER=provider, ARABIC_ANSWER_DRAFT_ENABLED=True,
                        ARABIC_ANSWER_CERTIFIED=False)
    assert ("ar" in supported_answer_languages(settings)) == (provider in {"grounded", "local_smol"})
    assert answer_language_certification(settings)["ar"] != "certified"


def test_factory_wires_grounded_arabic_opt_in(tmp_path):
    from app.services.vlm.factory import create_vlm_provider

    provider = create_vlm_provider(Settings(_env_file=None, VLM_PROVIDER="local_smol",
        SMOL_VLM_MODEL_PATH=str(tmp_path), ARABIC_ANSWER_DRAFT_ENABLED=True))
    answer = provider.generate_answer(QuestionContext(session_id=uuid4(), language="ar",
                                                     question_text="ماذا ترى أمامي؟", evidence_frames=[]))
    assert "لم تصلني" in answer.answer_text
    assert answer.uncertainty.reason_code == "grounded_arabic_draft"


def test_arabic_voice_and_text_api_without_backend_tts(voice, monkeypatch, memory_store):
    from tests.fixtures.evidence import sample_pipeline_evidence

    client, stt, _, runtime, _ = voice
    monkeypatch.setenv("ARABIC_ANSWER_DRAFT_ENABLED", "true")
    get_settings.cache_clear()
    runtime.tts = None
    sid, auth = start(client)
    memory_store.add_frame(sample_pipeline_evidence(session_id=UUID(sid), ocr_text="مخرج"))
    stt.text = "اقرأ اللافتة"
    spoken = post(client, sid, auth, language="ar", answer_language="ar").json()
    assert spoken["answer"]["language"] == "ar"
    assert "مخرج" in spoken["answer"]["answer_text"]
    assert "النص" in spoken["spoken_text"]
    assert spoken["speech"] is None and spoken["speech_error"] == "tts_unavailable"
    typed = client.post("/api/v1/questions", headers=auth,
        json={"session_id": sid, "question_text": stt.text, "language": "ar"})
    assert typed.status_code == 200 and typed.json()["language"] == "ar"
    caps = client.get("/api/v1/capabilities").json()
    assert set(caps["answer_languages"]) == {"en", "ar"}
    assert caps["answer_language_certification"]["ar"] == "draft_provider_only_not_benchmarked"
