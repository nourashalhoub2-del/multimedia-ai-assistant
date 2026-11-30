from types import SimpleNamespace

import pytest

from app.api.v1 import observations
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.vision.ocr_noise import incidental_ocr_noise
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.test_proactive_alerts import _frame, Clock, SID


@pytest.mark.parametrize("text", ["&", "4", '"', ":", "\\", "٤", "  &  ",
    "٢٢", "22", " ۲۲  ", "१२", "２２", "²²"])
def test_noise_hidden_from_labels_events_and_signs_but_readable(text, monkeypatch):
    clock = Clock()
    source = _frame(SID, texts=[(text, .99)]).model_copy(update={"captured_at": clock()})
    assert incidental_ocr_noise(text)
    assert observations.Observation.from_evidence(source).ocr_lines == []
    alerts = ProactiveAlertService(AlertPolicy(sign_terms=(text,)), clock=clock)
    alerts.observe(_frame(SID))
    assert not any(e.alert_type in ("new_text", "sign") for e in alerts.observe(source))
    monkeypatch.setattr(observations, "authorize_session", lambda *args: None)
    ingestion = SimpleNamespace(read_latest_text=lambda *args, **kwargs: SimpleNamespace(
        frame_id=source.frame_id, captured_at=source.captured_at, lines=source.ocr_lines,
        refreshed=True, processed_at=clock(), reason_code=None))
    read = observations.read_latest_text(SID, None, ingestion)
    assert [line.text for line in read.ocr_lines] == [text]
    assert source.ocr_lines[0].text == text


@pytest.mark.parametrize("language,question", [("en", "read text"), ("ar", "اقرأ النص")])
@pytest.mark.parametrize("text", ["4", "22", "٢٢", "۱۲"])
def test_read_text_intent_retains_short_digits(language, question, text):
    clock = Clock()
    source = _frame(SID, texts=[(text, .99)]).model_copy(update={"captured_at": clock()})
    answer = GroundedTemplateProvider(clock=clock).generate_answer(QuestionContext(session_id=SID,
        question_text=question, language=language, evidence_frames=[EvidenceFrame.from_frame_evidence(source)]))
    assert text in answer.answer_text


@pytest.mark.parametrize("text", ["Room 4", "4 & 5", "EXIT", "خروج", "A", "ب", "123", "٢٢٢", "2A", "2 2", "!!"])
def test_longer_lines_and_single_letters_remain(text):
    assert not incidental_ocr_noise(text)
    source = _frame(SID, texts=[(text, .99)])
    assert observations.Observation.from_evidence(source).ocr_lines == source.ocr_lines
    alerts = ProactiveAlertService()
    alerts.observe(_frame(SID))
    assert any(e.alert_type in ("new_text", "sign") for e in alerts.observe(source))
