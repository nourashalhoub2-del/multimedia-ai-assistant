"""Real SQL OCR retrieval, retained captures, HTTP isolation and grounding."""
from datetime import timedelta

import pytest
from app.api.deps import get_visual_memory_optional
from app.config import get_settings

from tests.integration.postgresql.test_historical_book_retrieval import world, ask  # noqa: F401
from tests.integration.postgresql.test_visual_retention_integrity import setup_memory  # noqa: F401

pytestmark = pytest.mark.postgresql


def seed_text(w, text, *, owner=None, confidence=.95, status='ok'):
    frame = w.seed(0, owner=owner or w.session)
    frame.ocr_lines = [frame.ocr_lines[0].model_copy(update={'text': text, 'confidence': confidence})]
    frame.provenance.ocr.status = status
    assert w.memory.refresh(frame, retention=timedelta(seconds=180), now=w.clock.now)
    assert w.store.refresh_frame(frame)
    return frame


@pytest.mark.parametrize('question,text,language', [
    ('What text did you read earlier?', 'EXIT', 'en'),
    ('Did you see the word EXIT before?', 'EXIT', 'en'),
    ('What room number did you see earlier?', 'Room 204', 'en'),
    ('ماذا قرأت من قبل؟', 'الغرفة ٢٠٤', 'ar'),
    ('هل رأيت كلمة خروج من قبل؟', 'خروج', 'ar'),
    ('What text did you read before?', 'Room 204', 'en'),
    ('What text did you see earlier?', 'EXIT', 'en'),
])
def test_ocr_beyond_recent_page_and_exact_expiry(world, question, text, language):
    w = world
    captured = seed_text(w, text)
    for i in range(26):
        unrelated = w.seed(20+i)
        unrelated.ocr_lines = []
        assert w.memory.refresh(unrelated, retention=timedelta(seconds=180), now=w.clock.now)
        assert w.store.refresh_frame(unrelated)
    w.clock.now = w.start+timedelta(seconds=113)
    result = ask(w, question, language)
    assert result['uncertainty']['reason_code'] == 'historical_text_found'
    assert text in result['answer_text']
    assert captured.captured_at.isoformat() not in result['answer_text']
    assert result['evidence_refs'][0]['frame_id'] == str(captured.frame_id)
    assert result['evidence_refs'][0]['ocr_snippets'] == [text]
    w.clock.now = w.start+timedelta(seconds=180)
    assert ask(w, question, language)['evidence_refs'] == []


def test_sql_literal_wildcards_and_foreign_session(world):
    w = world
    seed_text(w, 'EXIT', owner=w.other)
    seed_text(w, 'EX_T')
    w.clock.now = w.start+timedelta(seconds=92)
    assert ask(w, 'Did you see the word EXIT before?')['evidence_refs'] == []
    result = ask(w, 'Did you see the word EX_T before?')
    assert result['evidence_refs'][0]['ocr_snippets'] == ['EX_T']
    assert ask(w, 'Did you see the word EX%T before?')['evidence_refs'] == []
    response = w.client.post('/api/v1/questions', headers=w.auth,
        json={'session_id': str(w.other.session_id), 'question_text': 'What text did you read earlier?', 'language': 'en'})
    assert response.status_code in (403, 404)


@pytest.mark.parametrize('confidence,status', [(.49, 'ok'), (.95, 'failed'), (.95, 'skipped')])
def test_sql_ocr_uncertainty(world, confidence, status):
    w = world
    seed_text(w, 'Room 20?', confidence=confidence, status=status)
    w.clock.now = w.start+timedelta(seconds=92)
    result = ask(w, 'What room number did you see earlier?')
    assert result['uncertainty']['reason_code'] == 'historical_text_uncertain'
    assert 'Room 20?' in result['answer_text']
    assert '204' not in result['answer_text']


@pytest.mark.parametrize('action', ['withdraw', 'end'])
def test_sql_withdrawal_or_session_end_hides_retained_text(world, action):
    w = world
    seed_text(w, 'EXIT')
    w.clock.now = w.start+timedelta(seconds=92)
    assert ask(w, 'What text did you read earlier?')['evidence_refs']
    if action == 'end':
        w.registry.end_session(w.session.session_id)
    else:
        settings = get_settings().model_copy(update={'purge_evidence_on_camera_withdrawal': True})
        w.app.dependency_overrides[get_settings] = lambda: settings
        w.app.dependency_overrides[get_visual_memory_optional] = lambda: w.memory
        response = w.client.put(f'/api/v1/sessions/{w.session.session_id}/consent', headers=w.auth,
            json={'policy_version': 'phase7e', 'camera': False})
        assert response.status_code == 200, response.text
        assert not ask(w, 'What text did you read earlier?')['evidence_refs']
        return
    response = w.client.post('/api/v1/questions', headers=w.auth,
        json={'session_id': str(w.session.session_id), 'question_text': 'What text did you read earlier?', 'language': 'en'})
    assert response.status_code in (401, 403, 404, 410)


@pytest.mark.parametrize('language,text,question', [
    ('en', 'Room 204', 'What text did you read before?'),
    ('ar', 'الغرفة ٢٠٤', 'ماذا قرأت من قبل؟'),
])
def test_explicit_read_text_persistence_then_skipped_capture(world, language, text, question):
    from types import SimpleNamespace
    from uuid import uuid4
    from app.api.deps import get_frame_ingestion_optional
    from app.schemas.evidence import AnalysisRun
    from app.services.vision.ingestion import FrameIngestionService
    from app.services.vision.pipeline import VisionResult
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from tests.fixtures.evidence import sample_pipeline_evidence
    w = world
    original = sample_pipeline_evidence(frame_id=uuid4(), session_id=w.session.session_id, captured_at=w.clock.now)
    line = original.ocr_lines[0].model_copy(update={'text': text, 'confidence': .99})
    original.ocr_lines = []
    original.provenance.ocr = AnalysisRun(provider='synthetic', status='skipped')
    original.provenance.quality_issues = []
    cache = EphemeralVlmFrameCache()
    cache.put(w.session.session_id, original.frame_id, bytes(64*48*3), 64, 48, evidence=original)
    ingestion = FrameIngestionService(registry=w.registry, store=w.store, visual_memory=w.memory,
        runtime=SimpleNamespace(pipeline=lambda: SimpleNamespace(read_text=lambda image:
            ([line], AnalysisRun(provider='synthetic', status='ok')))),
        min_interval_ms=1000, rate_limit_per_minute=60, max_concurrent=1,
        retention=timedelta(seconds=180), clock=w.clock, vlm_frame_cache=cache)
    w.app.dependency_overrides[get_frame_ingestion_optional] = lambda: ingestion
    response = w.client.post(f'/api/v1/sessions/{w.session.session_id}/read-text', headers=w.auth)
    assert response.status_code == 200, response.text
    assert response.json()['ocr_lines'][0]['text'] == text
    assert ingestion._store_if_still_consented(w.session.session_id, VisionResult('complete', original))
    w.clock.now = w.start+timedelta(seconds=5)
    assert ask(w, question, language)['evidence_refs'][0]['frame_id'] == str(original.frame_id)
    newer = original.model_copy(deep=True)
    newer.frame_id, newer.captured_at = uuid4(), w.clock.now
    assert not ingestion._can_refresh_duplicate(w.memory.fetch_observations(w.session.session_id, [original.frame_id])[0], newer)
    assert ingestion._store_if_still_consented(w.session.session_id, VisionResult('complete', newer))
    result = ask(w, question, language)
    assert result['uncertainty']['reason_code'] == 'historical_text_found'
    assert result['evidence_refs'][0]['ocr_snippets'] == [text]
    w.clock.now = w.start+timedelta(seconds=180)
    assert ask(w, question, language)['evidence_refs'] == []


def test_current_room_identifier_uses_ocr_not_counting(world):
    w = world
    frame = seed_text(w, 'Room 204')
    w.clock.now = w.start+timedelta(seconds=5)
    result = ask(w, 'What is the number of the room?')
    assert '204' in result['answer_text']
    assert result['evidence_refs'][0]['frame_id'] == str(frame.frame_id)
    assert result['evidence_refs'][0]['ocr_snippets'] == ['Room 204']


@pytest.mark.parametrize('language,question,text', [
    ('en', 'What text did you read before?', 'EXIT'),
    ('ar', 'ماذا قرأت من قبل؟', 'خروج'),
])
def test_concise_dedup_keeps_sql_capture_evidence(world, language, question, text):
    w = world
    frames = [seed_text(w, text) for _ in range(3)]
    w.clock.now = w.start+timedelta(seconds=17)
    result = ask(w, question, language)
    assert result['answer_text'].count(text) == 1
    assert len(result['answer_text']) < 150 and '2026-' not in result['answer_text']
    assert len(result['evidence_refs']) == 3
    assert {ref['frame_id'] for ref in result['evidence_refs']} == {str(f.frame_id) for f in frames}
    assert all(ref['ocr_snippets'] == [text] for ref in result['evidence_refs'])
    w.clock.now = w.start+timedelta(seconds=180)
    assert not ask(w, question, language)['evidence_refs']
