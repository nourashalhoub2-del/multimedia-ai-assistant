"""Opt-in, 60 s CPU integration. Generated fixtures/SAPI speech; no phone/network.

VIEWSENSE_REAL_REPEATED_SESSION=1 opts in. No models are downloaded. This drives
the production sampler, worker, vision, memory, Whisper and SmolVLM providers.
It does not certify WebRTC, Samsung microphones, playback or real camera quality.
"""
import asyncio
import base64
import io
import json
import logging
import os
from pathlib import Path
import subprocess
import time
import wave
from datetime import timedelta

import pytest


def synthetic_question(reading=False):
    # Windows' existing speech engine; only known test words, no microphone.
    command = """Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$m = New-Object System.IO.MemoryStream
$s.SetOutputToWaveStream($m)
$s.Speak('What is in front of me?')
[Convert]::ToBase64String($m.ToArray())
$s.Dispose()
$m.Dispose()
"""
    if reading:
        command = command.replace("What is in front of me?", "Read the text.")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, text=True, timeout=30, check=True)
    import audioop  # Python 3.12 stdlib; test-only synthetic speech resampling
    with wave.open(io.BytesIO(base64.b64decode(result.stdout.strip())), "rb") as wav:
        pcm = wav.readframes(wav.getnframes())
        assert wav.getsampwidth() == 2 and wav.getnchannels() == 1
        pcm, _ = audioop.ratecv(pcm, 2, 1, wav.getframerate(), 16000, None)
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(16000)
        wav.writeframes(pcm)
    return output.getvalue()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_real_sixty_second_repeated_voice_session():
    if os.environ.get("VIEWSENSE_REAL_REPEATED_SESSION") != "1":
        pytest.skip("opt-in real local CPU integration")
    for key, value in {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
                       "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK": "True",
                       "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}.items():
        os.environ[key] = value
    from app.config import Settings
    from app.core.datetime_utils import utc_now
    from app.schemas.sessions import ConsentInput
    from app.schemas.questions import QuestionCreate
    from app.services.sessions.registry import InMemorySessionRegistry
    from app.services.storage.memory_store import MemoryStore
    from app.services.memory.visual_memory import InMemoryVisualMemory
    from app.services.vision.factory import VisionRuntime
    from app.services.vision.ingestion import FrameIngestionService
    from app.services.vision.ingest_worker import FrameIngestWorker
    from app.services.livekit.frame_sampler import LiveKitFrameSampler, SamplerLimits, VideoFramePacket
    from app.services.livekit.session_binding import expected_publisher_identity
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm.smol_vlm_provider import SmolVlmProvider
    from app.services.questions.question_service import QuestionService
    from app.services.questions.diagnostics import diagnostic_logger
    from app.services.speech.providers import FasterWhisperStt
    from app.services.speech.orchestrator import VoiceQuestionOrchestrator

    ocr = Path(r"D:\viewsense-models\ocr\paddlex-cache\official_models")
    settings = Settings(_env_file=None, VLM_PROVIDER="local_smol",
        SMOL_VLM_MODEL_PATH=r"C:\viewsense-models\smolvlm-256m-instruct",
        VISION_DETECTOR="yolo_onnx", VISION_DETECTOR_MODEL_PATH=r"C:\viewsense-models\yolo-world\yolo-world-s.onnx",
        VISION_DETECTOR_MIN_CONFIDENCE=.35, VISION_DEVICE="cpu", VISION_THREADS=1,
        VISION_OCR="paddleocr", VISION_OCR_DET_MODEL_DIR=str(ocr/"PP-OCRv5_mobile_det"),
        VISION_OCR_REC_MODEL_DIR=str(ocr/"en_PP-OCRv5_mobile_rec"),
        VISION_OCR_SECONDARY_REC_MODEL_DIR=str(ocr/"arabic_PP-OCRv5_mobile_rec"),
        VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR=str(ocr/"PP-LCNet_x1_0_textline_ori"),
        EMBEDDING_PROVIDER="openclip", EMBEDDING_MODEL_PATH=r"C:\viewsense-models\openclip\open_clip_pytorch_model.bin",
        VISION_STEP_TIMEOUT_SECONDS=30)
    runtime = VisionRuntime(settings)
    registry = InMemorySessionRegistry(session_ttl_seconds=3600, viewer_grant_ttl_seconds=600, max_viewer_grants=2)
    session, _ = registry.create_session(ConsentInput(policy_version="synthetic-test", camera=True,
                                                     microphone=True, live_stream=True))
    sid = session.session_id; store = MemoryStore(); memory = InMemoryVisualMemory()
    cache = EphemeralVlmFrameCache()
    ingestion = FrameIngestionService(registry=registry, store=store, visual_memory=memory, runtime=runtime,
        min_interval_ms=1000, rate_limit_per_minute=60, max_concurrent=1,
        retention=timedelta(hours=1), vlm_frame_cache=cache)
    smol = SmolVlmProvider(Path(settings.smol_vlm_model_path), image_cache=cache)
    service = QuestionService(store=store, vlm=smol, settings=settings, visual_memory=memory,
        current_frames=ingestion.current_frames, filter_current_scene=ingestion.filter_current_scene,
        wait_for_current_frame=ingestion.wait_for_current_frame, prepare_current_text=ingestion.read_latest_text,
        diagnostics=ingestion.question_diagnostics)
    report = {"scope": "offline generated fixtures and synthetic English voice; no phone/WebRTC",
              "questions": [], "diagnostics": [], "passed": False}
    class Capture(logging.Handler):
        def emit(self, record):
            if record.getMessage().startswith("question_diagnostics "):
                report["diagnostics"].append(json.loads(record.getMessage().split("question_diagnostics ")[1]))
    handler = Capture(); diagnostic_logger.addHandler(handler)
    root = Path(__file__).resolve().parents[2]/"benchmarks/fixtures/real"
    laptop = (root/"laptop_clean.jpg").read_bytes()
    cup = (root/"bottle_cup_clean.jpg").read_bytes()
    sign = (root/"exit_sign_clean.jpg").read_bytes()
    worker = FrameIngestWorker(ingestion, queue_max=1)
    sampler = LiveKitFrameSampler(registry=registry, ingestion=ingestion, limits=SamplerLimits(), ingest_worker=worker)
    worker._on_complete = sampler._on_worker_complete
    sub = sampler.bind_subscription(registry.media_snapshot(sid).room_name, expected_publisher_identity(sid))
    current_image = [laptop]
    async def stream():
        while True:
            sampler.on_video_frame(sub, VideoFramePacket(current_image[0], "image/jpeg", utc_now()))
            await asyncio.sleep(1)
    async def wait_for(predicate, timeout=30):
        deadline = time.monotonic()+timeout
        while not predicate():
            assert time.monotonic() < deadline, "background analysis did not recover"
            await asyncio.sleep(.1)
    task = None
    try:
        cold = time.perf_counter()
        # Warm actual providers once before the timed sustained session.
        await asyncio.to_thread(runtime.pipeline)
        await asyncio.to_thread(ingestion.ingest, session_id=sid, image_bytes=laptop,
            content_type="image/jpeg", captured_at=utc_now(), run_ocr=True)
        await asyncio.to_thread(smol._ensure_runtime)
        stt = await asyncio.to_thread(FasterWhisperStt, r"D:\viewsense-models\speech\faster-whisper-base",
                                      model_size="base", device="cpu", compute_type="int8")
        audio = await asyncio.to_thread(synthetic_question)
        report["cold_setup_seconds"] = time.perf_counter()-cold
        voice = VoiceQuestionOrchestrator(stt=stt, tts=None, answer_question=service.answer_question)
        initial_smol, initial_stt = smol._loaded, stt._model
        worker.start(); task = asyncio.create_task(stream())
        start = time.monotonic()
        cpu_start = time.process_time()
        for index in range(5):
            await asyncio.sleep(max(0, start+5+index*11-time.monotonic()))
            before = ingestion.counters.get("completed_detection", 0)
            begin = time.perf_counter()
            result = await asyncio.to_thread(voice.ask, session_id=sid, consent=session.consent,
                session_active=True, audio_wav=audio, language="en", speak=False)
            report["questions"].append({"index": index+1, "seconds": time.perf_counter()-begin,
                "reason": result.answer.uncertainty.reason_code,
                "laptop_answer": "laptop" in result.answer.answer_text.lower(),
                "detections_before": before, "detections_after": ingestion.counters.get("completed_detection", 0)})
            print("REAL_VOICE_RESULT", json.dumps(report["questions"][-1]), flush=True)
            assert report["questions"][-1]["laptop_answer"]
            assert result.answer.uncertainty.reason_code != "current_frame_analysis_pending"
        await asyncio.sleep(max(0, start+60-time.monotonic()))
        report["stationary_seconds"] = time.monotonic()-start
        report["stationary_process_cpu_seconds"] = time.process_time()-cpu_start
        report["stationary_cpu_percent_of_one_core"] = 100*report["stationary_process_cpu_seconds"]/report["stationary_seconds"]
        report["logical_cpus"] = os.cpu_count()
        assert report["stationary_seconds"] >= 60
        switched = utc_now(); current_image[0] = cup
        await wait_for(lambda: any(f.captured_at >= switched and any(d.label == "cup" for d in f.detections)
                                  for f in ingestion.current_observations(sid)))
        answer = await asyncio.to_thread(service.answer_question,
            QuestionCreate(session_id=sid, question_text="What is in front of me?", language="en"))
        assert "cup" in answer.answer_text.lower() and "laptop" not in answer.answer_text.lower()
        switched = utc_now(); current_image[0] = sign
        await wait_for(lambda: any(f.captured_at >= switched and any("EXIT" in l.text.upper() for l in f.ocr_lines)
                                  for f in ingestion.current_frames(sid)))
        reading_audio = await asyncio.to_thread(synthetic_question, True)
        read_result = await asyncio.to_thread(voice.ask, session_id=sid, consent=session.consent,
            session_active=True, audio_wav=reading_audio, language="en", speak=False)
        answer = read_result.answer
        assert "exit" in answer.answer_text.lower()
        report["reading_reason"] = answer.uncertainty.reason_code
        report["pipeline"] = ingestion.metrics(); report["worker"] = dict(vars(worker.stats))
        assert ingestion.counters["completed_detection"] >= 6
        assert any(d.get("smolvlm_status") == "success" for d in report["diagnostics"])
        assert len(cache._by_session[sid]) <= 8
        report["model_reuse"] = {"vision_builds": runtime.builds,
            "smol_reused": smol._loaded is initial_smol, "whisper_reused": stt._model is initial_stt}
        assert all([runtime.builds == 1, smol._loaded is initial_smol, stt._model is initial_stt])
        report["passed"] = True
    finally:
        if task is not None:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
        await worker.stop()
        diagnostic_logger.removeHandler(handler)
        report_path = os.environ.get("T2B1_REPORT_PATH")
        if report_path:
            Path(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
        smol.close()
        pipeline = runtime.pipeline(); runtime._close_providers(pipeline)
        if pipeline.executor is not None: pipeline.executor.shutdown()
