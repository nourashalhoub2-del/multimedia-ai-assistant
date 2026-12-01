"""Phase 6B: correctly transcribed questions through HTTP, without real STT."""
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.api.deps import get_visual_memory_optional
from app.config import get_settings
from app.schemas.sessions import ConsentRecord
from app.services.grounding.intent import classify_with_target
from app.services.memory.visual_memory import InMemoryVisualMemory
from tests.fixtures.evidence import sample_pipeline_evidence
from tests.test_question_specific_answers import det
from tests.test_voice_questions import voice, start, post  # noqa: F401


COUNTS = [
    ('How many cups can you see in front of me?', 'en'),
    ('Count the cups.', 'en'),
    ('What is the number of cups?', 'en'),
    ('كم عدد الأكواب أمامي؟', 'ar'),
    ('عُدّ الأكواب', 'ar'),
    ('عدد الأكواب', 'ar'),
    ('قديش في كوبايات قدامي؟', 'ar'),
]
HISTORY = [
    ('Did you see a laptop earlier?', 'en'),
    ('Did you see a laptop before?', 'en'),
    ('When did you see a laptop?', 'en'),
    ('هل رأيت لابتوب من قبل؟', 'ar'),
    ('هل شاهدت حاسوب محمول سابقًا؟', 'ar'),
    ('متى رأيت اللابتوب؟', 'ar'),
    ('سبق أن رأيت لابتوب؟', 'ar'),
    ('شفت لابتوب قبل شوي؟', 'ar'),
]


@pytest.fixture
def api(voice, monkeypatch, memory_store):
    client, stt, _, _, _ = voice
    monkeypatch.setenv('ARABIC_ANSWER_DRAFT_ENABLED', 'true')
    get_settings.cache_clear()
    sid, auth = start(client)
    now = datetime.now(timezone.utc)
    memory = InMemoryVisualMemory(max_frames_per_session=100)
    client.app.dependency_overrides[get_visual_memory_optional] = lambda: memory
    consent = ConsentRecord(policy_version='test', camera=True, recorded_at=now)

    def seed(age, labels, session_id=sid):
        item = sample_pipeline_evidence(session_id=UUID(session_id), ocr_text='EXIT').model_copy(update={
            'frame_id': uuid4(), 'captured_at': now-timedelta(seconds=age),
            'detections': [det(label) for label in labels],
        })
        memory.record(item, consent=consent, session_active=True, retention=timedelta(hours=2), now=now)
        if session_id == sid:
            memory_store.add_frame(item)
        return item

    def no_stt(*args):
        pytest.fail('Typed HTTP questions must not invoke STT')

    stt.on_call = no_stt
    return client, sid, auth, seed, stt


def ask(api, question, language):
    client, sid, auth, _, _ = api
    raw = '  '+question+'  '
    response = client.post('/api/v1/questions', headers=auth,
        json={'session_id': sid, 'question_text': raw, 'language': language})
    assert response.status_code == 200, response.text
    answer = response.json()
    assert answer['question_text'] == raw
    return answer


@pytest.mark.parametrize('question,language', COUNTS)
@pytest.mark.parametrize('count', [1, 2])
def test_requested_count_only_uses_current_target(api, question, language, count):
    seed = api[3]
    seed(60, ['cup'] * 5)
    current = seed(1, ['cup'] * count + ['laptop', 'chair'])
    answer = ask(api, question, language)
    assert (f'{count} cup' if language == 'en' else {1: 'كوب واحد', 2: 'كوبان'}[count]) in answer['answer_text']
    assert 'laptop' not in answer['answer_text'] and 'حاسوب' not in answer['answer_text']
    assert [r['frame_id'] for r in answer['evidence_refs']] == [str(current.frame_id)]


@pytest.mark.parametrize('question,language', HISTORY)
def test_target_history_survives_current_burst_without_similarity(api, question, language, monkeypatch):
    seed = api[3]
    past = seed(3600, ['laptop'])
    seed(3600, ['cup'], str(uuid4()))
    for age in range(25, 0, -1):
        seed(age / 2, ['laptop', 'chair'])

    def no_similarity(*args, **kwargs):
        pytest.fail('Targeted object history must not retrieve similar images')

    monkeypatch.setattr(InMemoryVisualMemory, 'search_similar', no_similarity)
    answer = ask(api, question, language)
    assert answer['answer_text'].startswith('Yes,' if language == 'en' else 'نعم')
    assert 'chair' not in answer['answer_text'] and 'كرسي' not in answer['answer_text']
    assert [r['frame_id'] for r in answer['evidence_refs']] == [str(past.frame_id)]


@pytest.mark.parametrize('question,language', [('Count widgets', 'en'), ('كم عدد الأشياء؟', 'ar')])
def test_unknown_count_target_is_uncertain_not_scene(api, question, language):
    api[3](1, ['cup', 'chair'])
    answer = ask(api, question, language)
    assert answer['uncertainty']['reason_code'] == 'count_target_unknown'
    assert answer['uncertainty']['level'] == 'high' and not answer['evidence_refs']


@pytest.mark.parametrize('question,language', COUNTS)
def test_count_does_not_borrow_old_objects(api, question, language):
    api[3](60, ['cup'] * 5)
    api[3](1, ['chair'])
    answer = ask(api, question, language)
    assert answer['uncertainty']['reason_code'] == 'object_not_detected'
    assert '5' not in answer['answer_text']


@pytest.mark.parametrize('question,language', [
    ('Did you see a laptop before in the last 5 seconds?', 'en'),
    ('هل رأيت لابتوب خلال 5 ثوان؟', 'ar'),
])
def test_current_only_history_window_cannot_establish_past(api, question, language):
    api[3](60, ['laptop'])
    api[3](1, ['laptop'])
    answer = ask(api, question, language)
    assert answer['uncertainty']['reason_code'] == 'historical_presence_uncertain'
    assert not answer['evidence_refs']


@pytest.mark.parametrize('route', ['typed', 'voice'])
def test_correct_arabic_ocr_transcript_routes_without_modification(api, route):
    client, sid, auth, seed, stt = api
    current = seed(1, ['cup'])
    raw = '  اِقْرَأ النَّص؟  '
    assert classify_with_target(raw, {'cup'}) == ('read_text', None)
    if route == 'typed':
        answer = ask(api, raw.strip(), 'ar')
    else:
        stt.on_call = None
        stt.text = raw
        response = post(client, sid, auth, language='ar', answer_language='ar')
        assert response.status_code == 200, response.text
        assert response.json()['transcript'] == raw
        answer = response.json()['answer']
    assert answer['question_text'] == raw and 'EXIT' in answer['answer_text']
    assert [r['frame_id'] for r in answer['evidence_refs']] == [str(current.frame_id)]
