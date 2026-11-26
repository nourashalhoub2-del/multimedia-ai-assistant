"""Opt-in targeted local CPU check; generated fixtures, no downloads or phone media."""
import os
import re
import time
from pathlib import Path
from uuid import uuid4

import pytest


@pytest.mark.integration
def test_bilingual_ocr_and_actual_complex_smol_answer():
    if os.environ.get('VIEWSENSE_REAL_T2B3') != '1':
        pytest.skip('opt-in CPU check')
    from PIL import Image
    from app.config import Settings
    from app.core.datetime_utils import utc_now
    from app.schemas.sessions import ConsentRecord
    from app.schemas.vlm import EvidenceFrame, QuestionContext
    from app.services.vision.factory import VisionRuntime
    from app.services.vision.preprocessing import DecodedImage
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm.smol_vlm_provider import SmolVlmProvider
    values = {}
    for line in Path(r'C:\viewsense-models\backend-demo312\start-viewsense-smolvlm.cmd').read_text().splitlines():
        match = re.fullmatch(r'set "([^=]+)=(.*)"', line)
        if match:
            os.environ[match[1]] = match[2]; values[match[1]] = match[2]
    settings = Settings(_env_file=None, **values)
    settings.vision_ocr_secondary_rec_model_dir = r'D:\viewsense-models\ocr\paddlex-cache\official_models\arabic_PP-OCRv5_mobile_rec'
    runtime = VisionRuntime(settings)
    pipeline = runtime.pipeline()
    cache = EphemeralVlmFrameCache()
    smol = SmolVlmProvider(Path(settings.smol_vlm_model_path), image_cache=cache)
    fixtures = Path(__file__).resolve().parents[2]/'benchmarks/fixtures/real'
    sid = uuid4()
    try:
        smol.warmup()
        for filename, expected in [('exit_sign_clean.jpg', 'exit'), ('arabic_exit_clean.jpg', 'مخرج')]:
            with Image.open(fixtures/filename) as image:
                image = image.convert('RGB')
                decoded = DecodedImage(image.width, image.height, image.tobytes())
            start = time.perf_counter()
            lines, run = pipeline.read_text(decoded)
            text = ' '.join(line.text for line in lines)
            print('REAL_OCR', filename, round(time.perf_counter()-start, 3), run.status, ascii(text), flush=True)
            assert run.status == 'ok' and expected in text.lower()
        def capture():
            now = utc_now()
            result = pipeline.process_frame(session_id=sid,
                consent=ConsentRecord(policy_version='synthetic', camera=True, recorded_at=now),
                session_active=True, captured_at=now, image_bytes=(fixtures/'laptop_clean.jpg').read_bytes(),
                declared_mime='image/jpeg', run_ocr=False)
            rgb, width, height = result.preview_rgb
            cache.put(sid, result.evidence.frame_id, rgb, width, height, evidence=result.evidence)
            return EvidenceFrame.from_frame_evidence(result.evidence)
        capture()  # warm detection and embedding
        evidence = capture()
        start = time.perf_counter()
        answer = smol.generate_answer(QuestionContext(session_id=sid, language='en',
            question_text='Describe the laptop and its position in this image.', evidence_frames=[evidence]))
        print('REAL_COMPLEX', round(time.perf_counter()-start, 3), answer.uncertainty.reason_code,
              answer.answer_text, flush=True)
        assert answer.uncertainty.reason_code == 'model_answer'
    finally:
        smol.close(); runtime._close_providers(pipeline)
        if pipeline.executor: pipeline.executor.shutdown()
