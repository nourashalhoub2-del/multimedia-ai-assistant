"""Opt-in local CPU benchmark; generated signs, no downloads or private frames."""
from __future__ import annotations

import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

import pytest

from app.config import Settings
from app.services.vision.factory import VisionRuntime
from app.services.vision.ocr_metrics import character_error_rate, ocr_lines_to_text
from tests.integration.test_vision_models_real import _decode
from tests.ocr_real_support import build_paddle_engine, ocr_env_ready, require_real_ocr
from app.services.vision.providers import OcrConfig, normalize_ocr
from tests.test_voice_questions import voice  # noqa: F401

pytestmark = [pytest.mark.integration, pytest.mark.real_ocr,
    pytest.mark.skipif(not ocr_env_ready() or not os.environ.get('VIEWSENSE_REAL_OCR_AR_REC_DIR'),
                       reason='Local English and Arabic model paths required')]


@pytest.fixture(scope='module')
def benchmark(tmp_path_factory):
    require_real_ocr()
    if sys.platform != 'win32':
        pytest.skip('Generated Arabic fixtures currently use Windows GDI+ shaping')
    output = tmp_path_factory.mktemp('bilingual-signs')
    renderer = Path(__file__).parents[1] / 'fixtures' / 'render_bilingual_signs.ps1'
    local_renderer = output / renderer.name
    local_renderer.write_text(renderer.read_text(encoding='utf-8'), encoding='utf-8-sig')
    subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                    str(local_renderer), '-OutputDirectory', str(output)], check=True, capture_output=True)
    baseline = build_paddle_engine()
    settings = Settings(
        _env_file=None, VISION_OCR='paddleocr', VISION_OCR_LANGUAGE='en',
        VISION_OCR_DET_MODEL_DIR=os.environ['VIEWSENSE_REAL_OCR_DET_DIR'],
        VISION_OCR_REC_MODEL_DIR=os.environ['VIEWSENSE_REAL_OCR_REC_DIR'],
        VISION_OCR_SECONDARY_REC_MODEL_DIR=os.environ['VIEWSENSE_REAL_OCR_AR_REC_DIR'],
        VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR=os.environ['VIEWSENSE_REAL_OCR_TEXTLINE_DIR'],
        VISION_OCR_ENABLE_MKLDNN=False, VISION_DETECTOR='none', EMBEDDING_PROVIDER='none',
    )
    runtime = VisionRuntime(settings)
    pipeline = runtime.pipeline()
    assert pipeline.ocr is not None, runtime.status()
    assert pipeline.ocr_config.languages == frozenset({'en', 'ar'})
    report = {'versions': pipeline.ocr.model_version, 'cases': {}}
    try:
        # Record first-call latency separately; three subsequent paired samples.
        for case in ('english', 'arabic', 'mixed_lines', 'mixed_row', 'mixed_inline', 'arabic_order', 'blank'):
            image = _decode((output / f'{case}.png').read_bytes())
            runs = {}
            for mode in ('english_only', 'bilingual'):
                times, texts, lines = [], [], []
                for _ in range(4):
                    start = time.perf_counter()
                    if mode == 'english_only':
                        raw = baseline.read(image, frozenset({'en'}))
                        lines = normalize_ocr(raw, width=image.width, height=image.height, config=OcrConfig())
                    else:
                        lines, run = pipeline.read_text(image)
                        assert run.status == 'ok', run
                    times.append((time.perf_counter() - start) * 1000)
                    texts.append(ocr_lines_to_text(lines))
                assert len(set(texts)) == 1, texts
                runs[mode] = {'text': texts[-1], 'first_ms': round(times[0], 2),
                              'warm_ms': [round(t, 2) for t in times[1:]],
                              'median_ms': round(statistics.median(times[1:]), 2),
                              'lines': [line.model_dump(mode='json') for line in lines]}
            report['cases'][case] = runs
            print(json.dumps({'case': case, **runs}, ensure_ascii=True))
        (output / 'benchmark.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
        print(f'BILINGUAL_REPORT={output / "benchmark.json"}')
        report['_output'] = output
        report['_pipeline'] = pipeline
        yield report
    finally:
        baseline.close()
        runtime.shutdown()


@pytest.mark.parametrize(('case', 'expected'), [
    ('english', 'DOOR CLOSED'), ('arabic', 'الباب مغلق'),
    ('mixed_lines', 'DOOR CLOSED الباب مغلق'), ('mixed_row', 'EXIT خروج'),
    ('mixed_inline', 'الباب CLOSED'), ('arabic_order', 'الدخول الخروج الاستقبال'), ('blank', ''),
])
def test_bilingual_generated_sign(benchmark, case, expected):
    result = benchmark['cases'][case]['bilingual']
    actual = result['text']
    cer = character_error_rate(reference=expected, hypothesis=actual)
    print(f'{case}: CER={cer:.4f} median_ms={result["median_ms"]}')
    assert cer == 0, (expected, actual, cer)
    assert len(result['lines']) == len({tuple(line['bbox'].values()) for line in result['lines']})
    for line in result['lines']:
        box = line['bbox']
        assert 0 <= box['x_min'] < box['x_max'] <= 1
        assert 0 <= box['y_min'] < box['y_max'] <= 1
        assert 0.5 <= line['confidence'] <= 1
    if case == 'english':
        assert actual == benchmark['cases'][case]['english_only']['text']
    if case == 'arabic':
        assert {line['language'] for line in result['lines']} == {'ar'}


def test_bilingual_preserves_existing_english_fixture_set(benchmark):
    from tests.fixtures.ocr_render import load_ocr_en_fixtures, render_ocr_case
    pipeline = benchmark['_pipeline']
    for case in load_ocr_en_fixtures()['cases']:
        lines, run = pipeline.read_text(_decode(render_ocr_case(case)))
        assert run.status == 'ok', run
        actual = ocr_lines_to_text(lines)
        assert actual == case['reference'], (case['id'], actual)
        assert all(line.language == 'en' for line in lines)


def test_bilingual_real_upload_and_read_text_api(benchmark, monkeypatch):
    from datetime import datetime, timezone
    from fastapi.testclient import TestClient
    from app.config import get_settings
    from app.main import create_app
    from tests.test_frame_ingestion_api import start, send

    env = {
        'APP_ENV': 'test', 'SESSION_AUTH_MODE': 'enforced',
        'SESSION_REGISTRY_BACKEND': 'memory', 'SESSION_STORE_BACKEND': 'memory',
        'VISUAL_MEMORY_BACKEND': 'memory', 'FRAME_INGESTION_ENABLED': 'true',
        'FRAME_INGEST_WORKER_ENABLED': 'false', 'VLM_PROVIDER': 'mock',
        'MEDIA_STREAMING_ENABLED': 'false', 'LIVEKIT_ROOM_CONTROL': 'none',
        'LIVEKIT_FRAME_SAMPLER_ENABLED': 'false', 'VOICE_QUESTIONS_ENABLED': 'false',
        'VISION_DETECTOR': 'none', 'EMBEDDING_PROVIDER': 'none',
        'VISION_OCR': 'paddleocr', 'VISION_OCR_LANGUAGE': 'en',
        'VISION_OCR_ENABLE_MKLDNN': 'false',
        'VISION_OCR_DET_MODEL_DIR': os.environ['VIEWSENSE_REAL_OCR_DET_DIR'],
        'VISION_OCR_REC_MODEL_DIR': os.environ['VIEWSENSE_REAL_OCR_REC_DIR'],
        'VISION_OCR_SECONDARY_REC_MODEL_DIR': os.environ['VIEWSENSE_REAL_OCR_AR_REC_DIR'],
        'VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR': os.environ['VIEWSENSE_REAL_OCR_TEXTLINE_DIR'],
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            assert client.get('/api/v1/capabilities').json()['ocr_languages'] == ['ar', 'en']
            for case, expected in [('mixed_lines', ['DOOR CLOSED', 'الباب مغلق']),
                                   ('arabic_order', ['الدخول', 'الخروج', 'الاستقبال'])]:
                sid, token = start(client)
                image = (benchmark['_output'] / f'{case}.png').read_bytes()
                response = send(client, sid, token, data=image,
                                captured=datetime.now(timezone.utc).isoformat())
                assert response.status_code == 200, response.text
                assert response.json()['ocr_status'] == 'ok', response.json()
                assert [line['text'] for line in response.json()['ocr_lines']] == expected
                current = client.get(f'/api/v1/sessions/{sid}/observations?current=true',
                    headers={'Authorization': f'Bearer {token}'})
                assert current.status_code == 200, current.text
                observation, = current.json()['observations']
                assert [line['text'] for line in observation['ocr_lines']] == expected
                assert observation['ocr_lines'] == response.json()['ocr_lines']
                path = f'/api/v1/sessions/{sid}/read-text'
                assert client.post(path).status_code == 401
                read = client.post(path, headers={'Authorization': f'Bearer {token}'})
                assert read.status_code == 200, read.text
                assert [line['text'] for line in read.json()['ocr_lines']] == expected
            sid, token = start(client, camera=False)
            assert client.post(f'/api/v1/sessions/{sid}/read-text',
                               headers={'Authorization': f'Bearer {token}'}).status_code == 403
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize('answer_language', ['en', 'ar'])
def test_real_arabic_evidence_in_typed_and_voice_reading(
    benchmark, voice, monkeypatch, memory_store, answer_language,
):
    """Real OCR evidence; controlled STT isolates routing from dialect accuracy."""
    from datetime import datetime, timezone
    from uuid import UUID
    from app.config import get_settings
    from tests.fixtures.evidence import sample_pipeline_evidence
    from tests.test_voice_questions import start, post

    client, stt, _, runtime, _ = voice
    monkeypatch.setenv('ARABIC_ANSWER_DRAFT_ENABLED', 'true')
    get_settings.cache_clear()
    runtime.tts = None  # demo uses device TTS
    sid, auth = start(client)
    image = _decode((benchmark['_output'] / 'arabic.png').read_bytes())
    lines, run = benchmark['_pipeline'].read_text(image)
    assert run.status == 'ok' and [line.text for line in lines] == ['الباب مغلق']
    evidence = sample_pipeline_evidence(session_id=UUID(sid)).model_copy(update={
        'captured_at': datetime.now(timezone.utc), 'ocr_lines': lines,
    })
    memory_store.add_frame(evidence)
    question = 'اقرأ النص' if answer_language == 'ar' else 'Read the text'
    typed = client.post('/api/v1/questions', headers=auth, json={
        'session_id': sid, 'question_text': question, 'language': answer_language,
    })
    assert typed.status_code == 200, typed.text
    stt.text = question
    response = post(client, sid, auth, language=answer_language, answer_language=answer_language)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['transcript'] == question
    assert 'الباب مغلق' in body['spoken_text']
    assert body['speech_error'] == 'tts_unavailable'
    for answer in (typed.json(), body['answer']):
        assert answer['language'] == answer_language
        assert 'الباب مغلق' in answer['answer_text']
        assert ('The text reads' if answer_language == 'en' else 'النص المكتوب') in answer['answer_text']
        assert [ref['frame_id'] for ref in answer['evidence_refs']] == [str(evidence.frame_id)]
