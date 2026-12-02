"""Arabic demo intents and HTTP answers, independent of real Whisper/models."""
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.config import get_settings
from app.services.grounding.intent import classify_with_target, normalize_question
from app.services.questions.retrieval_router import plan_question_retrieval
from app.schemas.vlm import QuestionContext
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.fixtures.evidence import sample_pipeline_evidence
from tests.test_question_specific_answers import NOW, det, frame
from tests.test_voice_questions import voice, start, post  # noqa: F401

CASES = [
    ('شو في قدامي', 'scene', None, 'كوب'),
    ('ماذا يوجد أمامي', 'scene', None, 'كوب'),
    ('شو عم تشوف', 'scene', None, 'كوب'),
    ('ماذا ترى', 'scene', None, 'كوب'),
    ('في لابتوب قدامي', 'find', 'laptop', 'نعم'),
    ('هل يوجد حاسوب أمامي', 'find', 'laptop', 'نعم'),
    ('قديش في كوبايات', 'count', 'cup', 'كوبان'),
    ('كم كوبًا يوجد', 'count', 'cup', 'كوبان'),
    ('شفت لابتوب قبل شوي', 'history', 'laptop', 'كان هناك حاسوب محمول'),
    ('هل رأيت حاسوبًا سابقًا', 'history', 'laptop', 'كان هناك حاسوب محمول'),
    ('اقرا المكتوب', 'read_text', None, 'EXIT'),
    ('اقرأ النص', 'read_text', None, 'EXIT'),
]

@pytest.mark.parametrize('question,intent,target,expected', CASES)
def test_levantine_and_formal_routing(question, intent, target, expected):
    assert classify_with_target(question, {'cup', 'laptop'}) == (intent, target)
    plan = plan_question_retrieval(question, detection_vocabulary=frozenset({'cup'}), now=NOW)
    assert plan.routed_intent == intent
    if intent == 'history':
        assert plan.observation_query.labels == ('laptop',)

@pytest.mark.parametrize('route', ['typed', 'voice'])
@pytest.mark.parametrize('question,intent,target,expected', CASES)
def test_arabic_routes_preserve_question_localize_and_store_history(
    voice, monkeypatch, memory_store, route, question, intent, target, expected
):
    client, stt, _, runtime, _ = voice
    monkeypatch.setenv('ARABIC_ANSWER_DRAFT_ENABLED', 'true')
    get_settings.cache_clear()
    runtime.tts = None
    sid, auth = start(client)
    now = datetime.now(timezone.utc)
    current = sample_pipeline_evidence(session_id=UUID(sid), ocr_text='EXIT').model_copy(update={
        'captured_at': now-timedelta(seconds=1),
        'detections': [det('cup'), det('cup'), det('laptop')],
    })
    past = current.model_copy(update={
        'frame_id': uuid4(), 'captured_at': now-timedelta(seconds=60),
        'detections': [det('laptop')], 'ocr_lines': [],
    })
    memory_store.add_frame(past)
    memory_store.add_frame(current)
    # Harakat, punctuation and whitespace survive the matching-only normalization.
    raw = '  '+question+'؟  '
    if route == 'typed':
        response = client.post('/api/v1/questions', headers=auth,
            json={'session_id': sid, 'question_text': raw, 'language': 'ar'})
        assert response.status_code == 200, response.text
        answer = response.json()
    else:
        stt.text = raw
        response = post(client, sid, auth, language='ar', answer_language='ar')
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['transcript'] == raw
        assert body['speech'] is None and body['speech_error'] == 'tts_unavailable'
        assert re.search('[\u0600-\u06ff]', body['spoken_text'])
        answer = body['answer']
    assert answer['question_text'] == raw and answer['language'] == 'ar'
    assert expected in answer['answer_text']
    assert not re.search('[A-Za-z]', answer['answer_text'].replace('EXIT', ''))
    assert not re.search('[A-Za-z]', answer['uncertainty']['message'])
    assert [ref['frame_id'] for ref in answer['evidence_refs']] == [str(past.frame_id if intent=='history' else current.frame_id)]
    history = client.get('/api/v1/history', headers=auth, params={'session_id': sid})
    assert history.status_code == 200, history.text
    item, = history.json()['items']
    assert item['question_text'] == raw and item['answer_id'] == answer['answer_id']
    assert item['answer_text'] == answer['answer_text'] and item['language'] == 'ar'
    caps = client.get('/api/v1/capabilities').json()
    assert 'ar' in caps['answer_languages']
    assert caps['answer_language_certification']['ar'] != 'certified'
    assert caps['ocr_languages'] == ['en']

@pytest.mark.parametrize('past,reason', [
    ([], 'historical_presence_uncertain'),
    ([frame(60, det('laptop', confidence=.2))], 'historical_presence_uncertain'),
    ([frame(60, det('chair'))], 'historical_object_not_detected'),
])
def test_arabic_history_never_uses_current_target_to_invent_a_past_sighting(past, reason):
    answer = GroundedTemplateProvider(clock=lambda: NOW).generate_answer(QuestionContext(
        session_id=uuid4(), language='ar', question_text='شفت لابتوب قبل شوي',
        evidence_frames=[frame(1, det('laptop')), *past]))
    assert answer.uncertainty.reason_code == reason
    assert not answer.answer_text.startswith('نعم')
    assert not re.search('[A-Za-z]', answer.answer_text)

@pytest.mark.parametrize('question', ['قديش في كوبايات', 'كم كوبًا يوجد'])
def test_arabic_count_uses_current_detections_and_localized_image_positions(question):
    current = frame(1, det('cup', (0,.2,.2,.8)), det('cup', (.8,.2,1,.8)))
    answer = GroundedTemplateProvider(clock=lambda: NOW).generate_answer(QuestionContext(
        session_id=uuid4(), language='ar', question_text=question,
        evidence_frames=[current, frame(60, det('cup'))]))
    assert 'كوبان' in answer.answer_text and '(2)' not in answer.answer_text
    assert 'واحد على اليسار' in answer.answer_text and 'واحد على اليمين' in answer.answer_text
    assert answer.uncertainty.level == 'low'
    assert [ref.frame_id for ref in answer.evidence_refs] == [current.frame_id]


def test_arabic_normalization_is_separate_and_disabled_answer_error_is_localized(voice):
    raw = 'كَمْ كُوبًا يُوجَد؟'
    assert normalize_question(raw) == 'كم كوبا يوجد؟'
    client, _, _, _, _ = voice
    sid, auth = start(client)
    response = client.post('/api/v1/questions', headers=auth,
        json={'session_id': sid, 'question_text': raw, 'language': 'ar'})
    assert response.status_code == 422
    body = response.json()
    assert body['error'] == 'unsupported_language'
    assert re.search('[\u0600-\u06ff]', body['message'])

@pytest.mark.parametrize('question', ['هل رايت حاسوب سابقا', 'قَدّيش في كُوبايات؟'])
def test_matching_tolerates_arabic_diacritics_and_missing_hamza(question):
    intent, target = classify_with_target(question, set())
    assert (intent, target) == (('history', 'laptop') if question.startswith('هل') else ('count', 'cup'))


def test_arabic_missing_current_objects_does_not_invent_zero_or_past_count():
    answer = GroundedTemplateProvider(clock=lambda: NOW).generate_answer(QuestionContext(
        session_id=uuid4(), language='ar', question_text='قديش في كوبايات',
        evidence_frames=[frame(1, det('chair')), frame(60, det('cup'), det('cup'))]))
    assert 'لا أرى أي كوب' in answer.answer_text and 'قد يخطئ' in answer.answer_text
    assert '(2)' not in answer.answer_text and answer.uncertainty.level == 'medium'


def test_arabic_history_retrieves_full_session_and_never_other_sessions():
    from app.config import Settings
    from app.schemas.questions import QuestionCreate
    from app.schemas.sessions import ConsentRecord
    from app.services.memory.visual_memory import InMemoryVisualMemory
    from app.services.storage.memory_store import MemoryStore
    from app.services.questions.question_service import QuestionService

    sid = uuid4()
    memory = InMemoryVisualMemory(max_frames_per_session=100)
    store = MemoryStore()
    consent = ConsentRecord(policy_version='test', camera=True, recorded_at=NOW)

    def record(age, label, session_id=sid):
        evidence = sample_pipeline_evidence(session_id=session_id, frame_id=uuid4()).model_copy(update={
            'captured_at': NOW-timedelta(seconds=age), 'detections': [det(label)], 'ocr_lines': [],
        })
        memory.record(evidence, consent=consent, session_active=True,
            retention=timedelta(hours=2), now=NOW)
        if session_id == sid:
            store.add_frame(evidence)
        return evidence

    past = record(3600, 'laptop')
    record(3600, 'cup', session_id=uuid4())
    for age in range(25, 0, -1):
        record(age, 'chair')
    service = QuestionService(store=store, visual_memory=memory, clock=lambda: NOW,
        vlm=GroundedTemplateProvider(clock=lambda: NOW),
        settings=Settings(_env_file=None, VLM_PROVIDER='grounded', ARABIC_ANSWER_DRAFT_ENABLED=True))
    answer = service.answer_question(QuestionCreate(session_id=sid, language='ar',
        question_text='شفت لابتوب قبل شوي'))
    assert 'نعم' in answer.answer_text and 'حاسوب محمول' in answer.answer_text
    assert [ref.frame_id for ref in answer.evidence_refs] == [past.frame_id]
    other = service.answer_question(QuestionCreate(session_id=sid, language='ar',
        question_text='هل رأيت كوبًا سابقًا'))
    assert not other.answer_text.startswith('نعم')
    assert other.uncertainty.reason_code == 'historical_object_not_detected'
