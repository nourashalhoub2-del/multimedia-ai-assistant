"""Bounded opt-in experiment; deadline overrides exist only in this test process."""
import os
import re
import json
import time
import threading
from contextvars import ContextVar
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from tests.integration.postgresql.test_private_image_storage import images_world, TTL  # noqa: F401

pytestmark = pytest.mark.postgresql


def test_selective_generation_experiment(images_world, monkeypatch):
    if os.environ.get("VIEWSENSE_PHASE8D") != "1":
        pytest.skip("Run scripts/run_phase8d_experiment.py for one bounded offline experiment")
    from PIL import Image
    from app.config import Settings
    from app.core.datetime_utils import utc_now
    from app.schemas.evidence import BoundingBox, ObjectDetection
    from app.schemas.vlm import EvidenceFrame
    from app.schemas.questions import QuestionCreate
    from app.schemas.sessions import ConsentRecord
    from app.services.questions.question_service import QuestionService
    from app.services.questions.diagnostics import request_trace
    from app.services.storage.memory_store import MemoryStore
    from app.services.vision.factory import VisionRuntime
    from app.services.speech.runtime import SpeechRuntime
    from app.services.vlm.smol_vlm_provider import SmolVlmProvider
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm.grounded_provider import GroundedTemplateProvider
    from app.services.vlm import smol_vlm_provider as current_module, historical_scene as history
    from app.services.vlm.smol_vlm_runtime import run_smol_vlm_inference
    from app.services.alerts.service import ProactiveAlertService, AlertPolicy
    from benchmarks.sysinfo import peak_rss_bytes

    root = Path(__file__).resolve().parents[4]
    result_path = root / "docs/results/phase8d-selective-generation.json"
    fixture_root = root / "backend/benchmarks/fixtures/real"
    data = {x["id"]: x for x in json.loads((root/"backend/benchmarks/data/real_vision_evidence.json").read_text())["images"]}
    report = {"scope": "isolated combined backend services; synthetic fixtures; no HTTP/phone activation",
              "matrix": "6/8 seconds x 16/24 tokens x current/history x office/laptop; two contention and two invalidation trials",
              "rows": [], "load": {}}
    began = time.perf_counter()
    def save():
        report["combined_process_peak_mib"] = peak_rss_bytes()/1048576
        result_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    def emit(row):
        report["rows"].append(row); save(); print(json.dumps(row, ensure_ascii=True), flush=True)

    values = {}
    for line in (root/"scripts/start-viewsense-postgres.cmd").read_text().splitlines():
        m = re.fullmatch(r'set "([^=]+)=(.*)"', line)
        if m: values[m[1]] = m[2]
    values.update(VLM_PROVIDER="local_smol", SMOL_VLM_HISTORICAL_SCENES_ENABLED=True,
        PRIVATE_IMAGE_STORAGE_ENABLED=True, SMOL_VLM_MODEL_PATH="C:/viewsense-models/smolvlm-256m-instruct",
        VISION_OCR_SECONDARY_REC_MODEL_DIR="D:/viewsense-models/ocr/paddlex-cache/official_models/arabic_PP-OCRv5_mobile_rec")
    settings = Settings(_env_file=None, **values)
    w = images_world
    vision = VisionRuntime(settings)
    speech = SpeechRuntime(settings)
    pipeline = None
    provider = SmolVlmProvider(Path(settings.smol_vlm_model_path), image_cache=EphemeralVlmFrameCache(), grounded_arabic=True)
    active = ContextVar("phase8d_row", default=None)
    state = SimpleNamespace(deadline=6., tokens=16, generation_event=None, generation_hook=None)
    def timed(key, fn, *args, **kwargs):
        start = time.perf_counter()
        try: return fn(*args, **kwargs)
        finally:
            row = active.get()
            if row is not None: row[key] = row.get(key, 0.) + (time.perf_counter()-start)*1000

    try:
        started = time.perf_counter(); pipeline = vision.pipeline()
        report["load"]["vision_build_seconds"] = time.perf_counter()-started
        def frame(name="laptop_clean", on_current_frame=None):
            now = utc_now()
            return pipeline.process_frame(session_id=uuid4(), captured_at=now, session_active=True,
                consent=ConsentRecord(policy_version="phase8d-synthetic", camera=True, recorded_at=now),
                image_bytes=(fixture_root/f"{name}.jpg").read_bytes(), declared_mime="image/jpeg",
                run_ocr=True, on_current_frame=on_current_frame)
        started = time.perf_counter(); warm = frame("exit_sign_clean")
        report["load"]["vision_warm_seconds"] = time.perf_counter()-started
        report["vision_warm_stages_ms"] = warm.timings_ms
        report["vision_status"] = {k: vars(v) for k,v in vision.status().items()}
        started = time.perf_counter(); stt, _ = speech.providers()
        report["load"]["speech_seconds"] = time.perf_counter()-started
        report["speech_status"] = {k: vars(v) for k,v in speech.status().items()}
        started = time.perf_counter(); provider._ensure_runtime()
        report["load"]["smol_seconds"] = time.perf_counter()-started
        assert provider._loaded is not None
        save(); print(json.dumps({"load":report["load"],"vision_status":report["vision_status"],"combined_peak_mib":report["combined_process_peak_mib"]}),flush=True)

        loaded = provider._loaded
        original_processor = loaded.processor
        class Processor:
            def __getattr__(self, name): return getattr(original_processor, name)
            def __call__(self, *a, **k): return timed("processor_ms", original_processor, *a, **k)
        loaded.processor = Processor()
        original_generate = loaded.model.generate
        def generate(**kwargs):
            row = active.get()
            row["preprocessing_ms"] = (time.perf_counter()-row.pop("runtime_started"))*1000
            if state.generation_event: state.generation_event.set()
            if state.generation_hook: state.generation_hook()
            started = time.perf_counter()
            output = original_generate(**kwargs)
            row["generation_ms"] = (time.perf_counter()-started)*1000
            tokens = output[0][kwargs["input_ids"].shape[-1]:]
            row.update(raw_answer=original_processor.decode(tokens, skip_special_tokens=True).strip(),
                       generated_tokens=int(tokens.shape[-1]), pixel_tensor_shape=list(kwargs["pixel_values"].shape))
            return output
        monkeypatch.setattr(loaded.model, "generate", generate)
        def runtime(*a, **k):
            row = active.get()
            row.update(requested_deadline=k["timeout_seconds"], effective_deadline=state.deadline,
                       effective_tokens=state.tokens, runtime_started=time.perf_counter())
            k.update(timeout_seconds=state.deadline, max_new_tokens=state.tokens)
            return run_smol_vlm_inference(*a, **k)
        monkeypatch.setattr(history, "run_smol_vlm_inference", runtime)
        monkeypatch.setattr(current_module, "run_smol_vlm_inference", runtime)
        original_decode = history._decode
        monkeypatch.setattr(history, "_decode", lambda *a: timed("jpeg_decode_ms", original_decode, *a))
        original_verify = history._verify_description
        monkeypatch.setattr(history, "_verify_description", lambda *a: timed("validation_ms", original_verify, *a))
        current_verify = current_module.verify_answer
        monkeypatch.setattr(current_module, "verify_answer", lambda *a, **k: timed("validation_ms", current_verify, *a, **k))
        original_query = w.memory.query
        monkeypatch.setattr(w.memory, "query", lambda *a, **k: timed("retrieval_ms", original_query, *a, **k))
        original_read = w.images.read_snapshot
        monkeypatch.setattr(w.images, "read_snapshot", lambda *a, **k: timed("snapshot_sql_ms", original_read, *a, **k))

        class Selective:
            provider_name = "local_smol"
            def generate_answer(self, context):
                if context.language == "en" and context.question_text == "Describe this image briefly.":
                    return provider.generate_answer(context)
                return GroundedTemplateProvider().generate_answer(context)
            def generate_historical_scene(self, *a, **k): return provider.generate_historical_scene(*a, **k)

        def authorize(sid):
            principal = w.registry.authenticate(w.token)
            assert principal.session_id == sid and principal.role == "owner"
        def seeded(name, historical):
            if not w.registry.get_session(w.session.session_id).consent.image_storage:
                w.consent(image_storage=True)
            ev = w.seed(); item = data[name]
            ev.ocr_lines = []
            ev.detections = [ObjectDetection(label=d["label"], confidence=d["confidence"], bbox=BoundingBox(
                x_min=d["bbox"][0], y_min=d["bbox"][1], x_max=d["bbox"][2], y_max=d["bbox"][3])) for d in item["detections"]]
            with Image.open(fixture_root/f"{name}.jpg") as im:
                im = im.convert("RGB"); im.thumbnail((512,512)); preview=(im.tobytes(),im.width,im.height)
            ev.provenance.processed_width, ev.provenance.processed_height = preview[1:]
            assert w.memory.refresh(ev, retention=TTL, now=w.clock())
            assert w.images.store(ev, preview)
            store = MemoryStore()
            if historical:
                w.clock.advance(30); clock = w.clock; question="Describe the scene you saw earlier."
            else:
                ev = ev.model_copy(update={"captured_at":utc_now()}); clock=utc_now; question="Describe this image briefly."
                provider._image_cache.put(ev.session_id,ev.frame_id,*preview,evidence=ev)
            provider._clock = clock; provider._templates._clock = clock
            store.add_frame(ev)
            service = QuestionService(store=store, vlm=Selective(), settings=settings,
                visual_memory=w.memory if historical else None, clock=clock,
                historical_images=w.images, authorize_historical_images=authorize)
            return ev, service, question
        def call(name, historical, seconds, tokens, kind="matrix", concurrency=False, fault=None):
            if time.perf_counter()-began > 300:
                emit(dict(kind=kind,status="not_run_wall_budget")); return
            ev,service,question=seeded(name,historical)
            state.deadline=seconds; state.tokens=tokens
            state.generation_event = threading.Event() if concurrency else None
            row=dict(kind=kind,seed_fixture=name,path="history" if historical else "current",deadline=seconds,tokens=tokens)
            worker=None; timer=None
            if fault:
                if fault == "expiry": w.clock.advance(149)
                def mutate():
                    if fault == "expiry": w.clock.advance(1)
                    else: w.consent(image_storage=False)
                def schedule():
                    nonlocal timer
                    timer=threading.Timer(.25,mutate); timer.start()
                state.generation_hook=schedule
            else: state.generation_hook=None
            if concurrency:
                def background():
                    assert state.generation_event.wait(15)
                    concurrent={"ordinary_qa_ms":[],"warning_evaluation_ms":None}
                    current_ev=ev.model_copy(deep=True, update={"captured_at":utc_now()})
                    ordinary_store=MemoryStore(); ordinary_store.add_frame(current_ev)
                    ordinary=QuestionService(store=ordinary_store,vlm=GroundedTemplateProvider(),settings=settings)
                    for q in ["What is in front of me?", "Do you see a chair?", "How many chairs?", "Is it safe to walk forward?"]:
                        t=time.perf_counter(); ordinary.answer_question(QuestionCreate(session_id=ev.session_id,question_text=q,language="en"))
                        concurrent["ordinary_qa_ms"].append((time.perf_counter()-t)*1000)
                    alerts=ProactiveAlertService(AlertPolicy(proximity_only=True))
                    synthetic=current_ev.model_copy(deep=True)
                    synthetic.detections=[ObjectDetection(label="chair",confidence=.95,bbox=BoundingBox(x_min=.05,y_min=.05,x_max=.95,y_max=.95))]
                    t=time.perf_counter(); events=alerts.observe_proximity(synthetic)
                    concurrent.update(warning_evaluation_ms=(time.perf_counter()-t)*1000,synthetic_warning_events=len(events))
                    t=time.perf_counter(); result=frame("laptop_clean")
                    concurrent.update(fresh_frame_ms=(time.perf_counter()-t)*1000, stages_ms=result.timings_ms,
                        detection_status=result.evidence.provenance.detection.status,ocr_status=result.evidence.provenance.ocr.status)
                    row["concurrent"] = concurrent
                worker=threading.Thread(target=background); worker.start()
            token=active.set(row); start=time.perf_counter()
            try:
                with request_trace(ev.session_id) as trace:
                    answer=service.answer_question(QuestionCreate(session_id=ev.session_id,question_text=question,language="en"))
                row.update(total_ms=(time.perf_counter()-start)*1000, final_answer=answer.answer_text,
                    decision=answer.uncertainty.reason_code,answer_source=trace["answer_source"],generation_outcome=trace["generation_outcome"],
                    gate_wait_ms=trace["inference_gate_wait_ms"],fallback_reason=trace["fallback_reason"])
                row["validation_status"] = ("not_reached_timeout" if answer.uncertainty.reason_code == "inference_timeout" else "executed_or_not_requested")
                row["accepted_generation"] = answer.uncertainty.reason_code in ("model_answer", "historical_model_answer")
                if fault: assert answer.uncertainty.reason_code != "historical_model_answer"
            finally:
                active.reset(token)
                if timer: timer.join(10)
                if worker: worker.join(45)
                state.generation_event=None; state.generation_hook=None
            emit(row)

        for seconds in (6.,8.):
            for tokens in (16,24):
                for historical in (False,True):
                    for name in ("office_clean","laptop_clean"):
                        call(name,historical,seconds,tokens)
        for seconds in (6.,8.): call("office_clean",True,seconds,16,"contention",True)
        for fault in ("expiry","revocation"): call("office_clean",True,8.,16,"invalidation_"+fault,fault=fault)
        report["elapsed_seconds"] = time.perf_counter()-began
        report["stable_launcher_unchanged"] = True
        save()
    finally:
        provider.close()
        if pipeline:
            vision._close_providers(pipeline)
            if pipeline.executor: pipeline.executor.shutdown()
