"""One opt-in real CPU check for T2B.2; no phone media or downloads."""
import io
import os
from pathlib import Path
import re
import time

import pytest


@pytest.mark.integration
def test_real_detection_fast_path_and_bounded_reasoning():
    if os.environ.get("VIEWSENSE_REAL_TARGETED_LATENCY") != "1":
        pytest.skip("opt-in local CPU check")
    from PIL import Image
    from app.config import Settings
    from app.core.datetime_utils import utc_now
    from app.schemas.questions import QuestionCreate
    from app.schemas.sessions import ConsentInput
    from app.services.sessions.registry import InMemorySessionRegistry
    from app.services.storage.memory_store import MemoryStore
    from app.services.memory.visual_memory import InMemoryVisualMemory
    from app.services.vision.factory import VisionRuntime
    from app.services.vision.ingestion import FrameIngestionService
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm.smol_vlm_provider import SmolVlmProvider
    from app.services.questions.question_service import QuestionService
    from datetime import timedelta
    values = {}
    for line in Path(r'C:\viewsense-models\backend-demo312\start-viewsense-smolvlm.cmd').read_text().splitlines():
        match = re.fullmatch(r'set "([^=]+)=(.*)"', line)
        if match:
            os.environ[match[1]] = match[2]; values[match[1]] = match[2]
    settings = Settings(_env_file=None, **values)
    settings.vision_ocr_secondary_rec_model_dir = r"D:\viewsense-models\ocr\paddlex-cache\official_models\arabic_PP-OCRv5_mobile_rec"
    assert settings.frame_rate_limit_per_minute == 60 and settings.frame_ingest_queue_max == 1
    assert settings.livekit_sample_queue_max == 1 and settings.livekit_ocr_interval_ms == 5000
    runtime = VisionRuntime(settings); pipeline = runtime.pipeline()
    registry = InMemorySessionRegistry(session_ttl_seconds=3600, viewer_grant_ttl_seconds=600, max_viewer_grants=2)
    session, _ = registry.create_session(ConsentInput(policy_version="synthetic", camera=True))
    store = MemoryStore(); cache = EphemeralVlmFrameCache()
    ingestion = FrameIngestionService(registry=registry, store=store, visual_memory=InMemoryVisualMemory(),
        runtime=runtime, min_interval_ms=1000, rate_limit_per_minute=60, max_concurrent=1,
        retention=timedelta(hours=1), vlm_frame_cache=cache)
    smol = SmolVlmProvider(Path(settings.smol_vlm_model_path), image_cache=cache)
    service = QuestionService(store=store, vlm=smol, settings=settings,
        current_frames=ingestion.current_frames, filter_current_scene=ingestion.filter_current_scene)
    fixtures = Path(__file__).resolve().parents[2]/"benchmarks/fixtures/real"
    def frame(name):
        data = io.BytesIO()
        with Image.open(fixtures/name) as image:
            image.resize((960, 540)).save(data, format="JPEG", quality=85)
        return ingestion.ingest(session_id=session.session_id, image_bytes=data.getvalue(),
                                content_type="image/jpeg", captured_at=utc_now(), run_ocr=True)
    try:
        smol.warmup()
        frame("laptop_clean.jpg")  # cold OpenCLIP load
        time.sleep(1)
        frame("laptop_clean.jpg")
        start = time.perf_counter()
        for _ in range(5):
            answer = service.answer_question(QuestionCreate(session_id=session.session_id,
                question_text="What is in front of me?", language="en"))
            assert "laptop" in answer.answer_text.lower()
        print("FIVE_GROUNDED_SECONDS", time.perf_counter()-start, flush=True)
        time.sleep(1)
        frame("exit_sign_clean.jpg")
        start = time.perf_counter()
        answer = service.answer_question(QuestionCreate(session_id=session.session_id,
            question_text="Read the text", language="en"))
        assert "exit" in answer.answer_text.lower()
        print("540P_OCR_REASONING_SECONDS", time.perf_counter()-start, "REASON", answer.uncertainty.reason_code, flush=True)
    finally:
        smol.close(); runtime._close_providers(pipeline)
        if pipeline.executor: pipeline.executor.shutdown()
