from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.grounding.intent import classify
from app.services.memory.query import matches
from app.services.questions.historical_text import answer_historical_text, history_query, text_target
from app.services.questions.question_service import QuestionService
from app.services.questions.retrieval_router import plan_question_retrieval
from tests.fixtures.evidence import sample_pipeline_evidence

NOW = datetime(2026, 11, 29, 13, tzinfo=timezone.utc)


@pytest.mark.parametrize('question', [
    'What text did you read earlier?', 'Did you see the word EXIT before?',
    'What room number did you see earlier?', 'ماذا قرأت من قبل؟',
    'هل رأيت كلمة خروج من قبل؟', 'What did you read earlier?',
    'Was the word EXIT seen before?', 'ما رقم الغرفة الذي رأيته سابقاً؟',
    'What text did you read before?', 'What text did you see earlier?',
    'What writing did you see before?', 'شو النص اللي شفته قبل شوي؟',
])
def test_history_routing(question):
    assert classify(question) == 'historical_text'
    plan = plan_question_retrieval(question, detection_vocabulary=frozenset({'room'}), now=NOW)
    assert plan.run_visual_memory_query and not plan.run_semantic_similarity
    assert plan.observation_query.has_text


@pytest.mark.parametrize('question,intent', [
    ('Read the sign', 'read_text'), ('Is there any text?', 'text_presence'),
    ('Did you see a book before?', 'history'), ('اقرأ النص', 'read_text'),
    ('Is it safe to cross? Read the earlier sign.', 'safety'),
    ('What is the number of the room?', 'read_text'),
    ('What text can you read now?', 'read_text'), ('ماذا قرأت الآن؟', 'read_text'),
    ('ما رقم الغرفة؟', 'read_text'), ('What is the number of rooms?', 'count'),
])
def test_existing_routing(question, intent):
    assert classify(question) == intent


def evidence(sid, text='EXIT', age=92, confidence=.95, status='ok', issues=()):
    frame = sample_pipeline_evidence(frame_id=uuid4(), session_id=sid,
                                     captured_at=NOW-timedelta(seconds=age))
    frame.ocr_lines = [frame.ocr_lines[0].model_copy(update={'text': text, 'confidence': confidence})]
    frame.provenance.ocr.status = status
    frame.provenance.quality_issues = list(issues)
    return frame


def ask(frames, question='Did you see the word EXIT before?', language='en', sid=None):
    sid = sid or (frames[0].session_id if frames else uuid4())
    memory = SimpleNamespace(query=lambda owner, query: SimpleNamespace(
        observations=[f for f in frames if f.session_id == owner and matches(f, query)]))
    return answer_historical_text(QuestionCreate(session_id=sid, question_text=question, language=language), memory, NOW)


@pytest.mark.parametrize('question,text,language', [
    ('Did you see the word EXIT before?', 'EXIT', 'en'),
    ('هل رأيت كلمة خروج من قبل؟', 'خروج', 'ar'),
    ('What room number did you see earlier?', 'Room 204', 'en'),
    ('ماذا قرأت من قبل؟', 'الغرفة ٢٠٤', 'ar'),
])
def test_verbatim_grounding_and_capture_age(question, text, language):
    frame = evidence(uuid4(), text)
    result = ask([frame], question, language)
    assert result.uncertainty.reason_code == 'historical_text_found'
    assert text in result.answer_text
    assert frame.captured_at.isoformat() not in result.answer_text
    assert result.evidence_refs[0].frame_id == frame.frame_id
    assert result.evidence_refs[0].captured_at == frame.captured_at
    assert result.evidence_refs[0].ocr_snippets == [text]


@pytest.mark.parametrize('updates', [dict(confidence=.49), dict(status='failed'),
    dict(status='skipped'), dict(issues=['image_blurry'])])
def test_unreliable_text_never_becomes_confirmed(updates):
    result = ask([evidence(uuid4(), **updates)])
    assert result.uncertainty.reason_code == 'historical_text_uncertain'
    assert result.uncertainty.level == 'high'


def test_bare_number_has_no_invented_room_meaning():
    result = ask([evidence(uuid4(), '204')], 'What room number did you see earlier?')
    assert result.uncertainty.reason_code == 'historical_text_uncertain'
    assert '“204”' in result.answer_text


def test_ambiguous_or_multiple_room_numbers_remain_uncertain():
    sid = uuid4()
    for frames in ([evidence(sid, 'Room 20?')],
                   [evidence(sid, 'Room 204'), evidence(sid, 'Room 205', age=100)]):
        result = ask(frames, 'What room number did you see earlier?')
        assert result.uncertainty.reason_code == 'historical_text_uncertain'
        assert '206' not in result.answer_text


@pytest.mark.parametrize('age', [0, 180, 181, -1])
def test_current_future_and_expired_are_not_history(age):
    assert not ask([evidence(uuid4(), age=age)]).evidence_refs


def test_literal_match_not_fuzzy_or_substring():
    assert not ask([evidence(uuid4(), 'EXITED')]).evidence_refs
    assert text_target('Did you see the word EXIT before?') == 'EXIT'
    assert text_target('هل رأيت كلمة خروج من قبل؟') == 'خروج'
    assert text_target('Did you read "Room 204" earlier?') == 'Room 204'
    assert text_target('What word did you read earlier?') is None


def test_foreign_frames_and_unavailable_memory_fail_closed():
    foreign = evidence(uuid4())
    assert not ask([foreign], sid=uuid4()).evidence_refs
    body = QuestionCreate(session_id=uuid4(), question_text='What text did you read earlier?', language='en')
    assert answer_historical_text(body, None, NOW).uncertainty.reason_code == 'historical_text_unavailable'


def test_covered_camera_never_called_for_historical_text():
    sid = uuid4()
    frame = evidence(sid)
    def forbidden(*args):
        pytest.fail('Historical OCR must not use the current camera or a VLM')
    stored = []
    service = QuestionService(settings=Settings(_env_file=None),
        store=SimpleNamespace(add_question_answer=stored.append), vlm=SimpleNamespace(generate_answer=forbidden),
        visual_memory=SimpleNamespace(query=lambda *args: SimpleNamespace(observations=[frame])),
        clock=lambda: NOW, prepare_current_text=forbidden, wait_for_current_frame=forbidden,
        current_frames=forbidden, filter_current_scene=forbidden)
    result = service.answer_question(QuestionCreate(session_id=sid, question_text='What text did you read earlier?', language='en'))
    assert result.evidence_refs[0].frame_id == frame.frame_id
    assert stored == [result]


def test_text_only_query_skips_empty_observations():
    frame = evidence(uuid4())
    frame.ocr_lines = []
    assert not matches(frame, history_query('What text did you read earlier?', NOW))


@pytest.mark.parametrize('age', [1, 5, 15, 16])
@pytest.mark.parametrize('question', ['What text did you read before?', 'What text did you see earlier?'])
def test_recent_explicit_reading_is_eligible(question, age):
    result = ask([evidence(uuid4(), age=age)], question)
    assert result.uncertainty.reason_code == 'historical_text_found'


def test_room_identifier_does_not_become_detector_count():
    from app.services.grounding.intent import classify_with_target
    assert classify_with_target('What is the number of the room?', {'room', 'door'}) == ('read_text', None)
    assert text_target('What text did you read before?') is None
    assert text_target('What text did you see earlier?') is None


def test_history_reliability_trace_contains_no_ocr_text(monkeypatch):
    from app.services.questions import history_trace
    events = []
    monkeypatch.setattr(history_trace, 'emit', lambda *args, **kwargs: events.append(kwargs))
    result = ask([evidence(uuid4(), confidence=.49)])
    assert result.uncertainty.reason_code == 'historical_text_uncertain'
    assert events[-1]['diagnostics']['low_confidence'] == 1
    assert 'EXIT' not in str(events)
