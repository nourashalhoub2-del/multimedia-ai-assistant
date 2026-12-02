"""Concise answers keep independent, unchanged structured citations."""
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.grounding.intent import classify, classify_with_target
from app.services.questions.historical_text import text_target
from app.services.questions.historical_text_wording import room_reading
from tests.test_historical_text import NOW, ask, evidence


@pytest.mark.parametrize('language,question,text,second', [
    ('en', 'What text did you read before?', 'EXIT', 'ROOM 205'),
    ('ar', 'ماذا قرأت من قبل؟', 'خروج', 'الغرفة ٢٠٥'),
])
def test_short_deduplicated_answer_preserves_all_capture_refs(language, question, text, second):
    sid = uuid4()
    frames = [evidence(sid, text, age=17), evidence(sid, text, age=18), evidence(sid, second, age=17)]
    result = ask(frames, question, language)
    assert result.answer_text.count(text) == 1
    assert result.answer_text.count(second) == 1
    assert '17' in result.answer_text
    assert len(result.answer_text) < 200 and '\n' not in result.answer_text
    assert '2026-' not in result.answer_text
    assert [ref.frame_id for ref in result.evidence_refs] == [f.frame_id for f in frames]
    assert [ref.captured_at for ref in result.evidence_refs] == [f.captured_at for f in frames]


@pytest.mark.parametrize('language,question,text', [
    ('en', 'Did you see the word EXIT before?', 'EXIT'),
    ('ar', 'هل رأيت كلمة خروج من قبل؟', 'خروج'),
])
def test_specific_word_confirmation_omits_irrelevant_line_content(language, question, text):
    frame = evidence(uuid4(), f'{text} OPEN DAILY 9AM')
    result = ask([frame], question, language)
    assert result.answer_text.startswith('Yes,' if language == 'en' else 'نعم')
    assert text in result.answer_text and 'DAILY' not in result.answer_text
    assert result.evidence_refs[0].ocr_snippets == [frame.ocr_lines[0].text]
    assert len(result.answer_text) < 80


@pytest.mark.parametrize('language,question,text', [
    ('en', 'Did you see the word BANANA before?', 'EXIT'),
    ('ar', 'هل رأيت كلمة موز من قبل؟', 'خروج'),
])
def test_absent_word_is_uncertain_never_false_negative(language, question, text):
    result = ask([evidence(uuid4(), text)], question, language)
    assert result.uncertainty.level == 'high'
    assert result.uncertainty.reason_code == 'historical_text_not_found'
    assert not result.evidence_refs
    assert 'never' not in result.answer_text and 'لم أر' not in result.answer_text


def test_repeated_weak_readings_do_not_gain_confidence():
    sid = uuid4()
    result = ask([evidence(sid, confidence=.49, age=age) for age in [17, 18, 19]])
    assert result.answer_text.count('EXIT') == 1
    assert result.uncertainty.level == 'high'
    assert result.uncertainty.reason_code == 'historical_text_uncertain'
    assert len(result.evidence_refs) == 3


@pytest.mark.parametrize('text,expected', [
    ('ROOM 205 OPEN DAILY PHONE 777', 'ROOM 205'), ('الغرفة رقم ٢٠٥ هاتف ٧٧٧', 'الغرفة رقم ٢٠٥'),
    ('ROOM 20?', None), ('ROOM 2O5', None), ('ROOM 20 5', None), ('ROOM ٢٠٥', 'ROOM ٢٠٥'),
    ('ROOM205', 'ROOM205'),
])
def test_room_extraction_never_repairs_digits(text, expected):
    assert room_reading(text) == expected


@pytest.mark.parametrize('question', ['What room no did you see earlier?', 'شو نمرة الغرفة من قبل؟',
    'What is the room number?', 'ما نمرة الغرفة؟'])
def test_room_routing(question):
    expected = 'historical_text' if 'earlier' in question or 'من قبل' in question else 'read_text'
    assert classify(question) == expected
    assert classify_with_target(question, {'room', 'door'}) == (expected, None)


def test_room_answer_prioritizes_identifier_preserves_full_snippet():
    sid = uuid4()
    original = 'ROOM 205 OPEN DAILY PHONE 777'
    result = ask([evidence(sid, original)], 'What room number did you see earlier?')
    assert 'ROOM 205' in result.answer_text and '777' not in result.answer_text
    assert result.evidence_refs[0].ocr_snippets == [original]
    general = ask([evidence(sid, original)], 'What text did you read before?')
    assert 'ROOM 205' in general.answer_text and '777' not in general.answer_text


@pytest.mark.parametrize('question', ['Did you see the word BANANA?', 'Have you seen the word BANANA before?',
    'Did you ever read the word BANANA?', 'هل رأيت كلمة موز؟'])
def test_absent_word_natural_questions_have_literal_route(question):
    assert classify(question) == 'historical_text'
    assert text_target(question) in ('BANANA', 'موز')


def test_latest_age_does_not_redate_older_citations():
    sid = uuid4()
    older, recent = evidence(sid, 'EXIT', age=92), evidence(sid, 'ROOM 205', age=17)
    result = ask([older, recent], 'What text did you read before?')
    assert 'latest reading' in result.answer_text and '17' in result.answer_text
    assert result.evidence_refs[0].captured_at == NOW-timedelta(seconds=92)


def test_long_text_stays_whole_in_evidence_not_spoken():
    text = 'unbrokenword' * 20
    result = ask([evidence(uuid4(), text)], 'What text did you read before?')
    assert len(result.answer_text) < 100
    assert result.evidence_refs[0].ocr_snippets == [text]


def test_expired_and_foreign_repetitions_cannot_confirm_word():
    owner = uuid4()
    frames = [evidence(owner, age=180), evidence(uuid4(), age=17)]
    result = ask(frames, sid=owner)
    assert not result.evidence_refs and result.uncertainty.level == 'high'


@pytest.mark.parametrize('question', ['Did you see the word EXIT?', 'هل سبق أن شاهدت كلمة خروج؟'])
def test_word_without_before_is_historical(question):
    assert classify(question) == 'historical_text'


@pytest.mark.parametrize('question', ['What was the room number?', 'شو كانت نمرة الغرفة؟', 'ما كان رقم الغرفة؟'])
def test_past_room_identifiers_are_history(question):
    assert classify(question) == 'historical_text'
    assert classify_with_target(question, {'room'}) == ('historical_text', None)


def test_voice_transcript_is_routed_verbatim_and_not_silently_repaired():
    from app.schemas.sessions import ConsentRecord
    from app.services.questions.historical_text import answer_historical_text
    from app.services.speech.orchestrator import VoiceQuestionOrchestrator
    from app.services.speech.providers import Transcript
    from tests.test_voice_questions import wav
    from app.services.memory.query import matches
    sid = uuid4()
    frame = evidence(sid, 'EXIT', age=17)
    memory = SimpleNamespace(query=lambda owner, query: SimpleNamespace(
        observations=[frame] if owner == sid and matches(frame, query) else []))
    class StubStt:
        languages = {'en'}
        text = 'Did you see the word BANANA?'
        def transcribe(self, audio, language):
            return Transcript(self.text, language, .99)
    stt = StubStt()
    seen = []
    def answer(body):
        seen.append(body.question_text)
        return answer_historical_text(body, memory, NOW)
    service = VoiceQuestionOrchestrator(stt=stt, tts=None, answer_question=answer)
    consent = ConsentRecord(policy_version='synthetic', microphone=True, recorded_at=NOW)
    def request():
        return service.ask(session_id=sid, consent=consent, session_active=True,
                           audio_wav=wav(), language='en', speak=False)
    absent = request()
    assert absent.transcript == stt.text == seen[-1]
    assert absent.answer.uncertainty.reason_code == 'historical_text_not_found'
    stt.text = 'Did you see the word EXIT?'
    found = request()
    assert found.answer.uncertainty.reason_code == 'historical_text_found'
    assert len(found.spoken_text) < 80
    stt.text = 'Did you see the word EGGSIT?'
    changed = request()
    assert changed.transcript == seen[-1] == stt.text
    assert changed.answer.uncertainty.reason_code == 'historical_text_not_found'
