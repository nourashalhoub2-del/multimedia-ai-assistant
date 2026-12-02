"""Phase 8F production scope, contention and successful-generation invalidation."""
import os
import json
import re
import time
from pathlib import Path

import pytest
from tests.integration.postgresql.test_private_image_storage import images_world, TTL  # noqa: F401

pytestmark=pytest.mark.postgresql


def test_phase8f_integration(images_world,monkeypatch):
    if os.environ.get("VIEWSENSE_PHASE8F")!="1": pytest.skip("final bounded experiment opt-in")
    from app.core.exceptions import UnauthorizedError
    import torch
    from PIL import Image
    from app.config import Settings
    from app.core.datetime_utils import utc_now
    from app.schemas.sessions import ConsentRecord
    from app.schemas.evidence import ObjectDetection,BoundingBox
    from app.schemas.questions import QuestionCreate
    from app.services.vision.factory import VisionRuntime
    from app.services.speech.runtime import SpeechRuntime
    from app.services.storage.memory_store import MemoryStore
    from app.services.questions.question_service import QuestionService
    from app.services.questions.diagnostics import request_trace
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm.smol_vlm_provider import SmolVlmProvider
    from app.services.inference_gate import GATE
    from benchmarks.sysinfo import peak_rss_bytes

    root=Path(__file__).resolve().parents[4]; fixtures=root/"backend/benchmarks/fixtures/real"
    values={}
    for line in (root/"scripts/start-viewsense-postgres.cmd").read_text().splitlines():
        m=re.fullmatch(r'set "([^=]+)=(.*)"',line)
        if m: values[m[1]]=m[2]
    values.update(VLM_PROVIDER="local_smol",SMOL_VLM_HISTORICAL_SCENES_ENABLED=True,PRIVATE_IMAGE_STORAGE_ENABLED=True,
        SMOL_VLM_SELECTIVE_SCENES_ENABLED=True,SMOL_VLM_FOUR_THREAD_SCOPE_ENABLED=True,
        VISION_OCR_SECONDARY_REC_MODEL_DIR="D:/viewsense-models/ocr/paddlex-cache/official_models/arabic_PP-OCRv5_mobile_rec")
    settings=Settings(_env_file=None,**values)
    vision=VisionRuntime(settings); pipeline=vision.pipeline(); speech=SpeechRuntime(settings)
    now=utc_now()
    pipeline.process_frame(session_id=images_world.session.session_id,captured_at=now,session_active=True,
        consent=ConsentRecord(policy_version="synthetic",camera=True,recorded_at=now),
        image_bytes=(fixtures/"exit_sign_clean.jpg").read_bytes(),declared_mime="image/jpeg")
    speech.providers()
    cache=EphemeralVlmFrameCache()
    provider=SmolVlmProvider(Path("C:/viewsense-models/smolvlm-256m-instruct"),image_cache=cache,grounded_arabic=True,four_thread_scope=True)
    provider._ensure_runtime()
    report={"threads_after_full_load":torch.get_num_threads(),"trial_threads":4,"deadline":6,"rows":[]}
    row={}
    original=provider._loaded.model.generate
    generation_event = __import__("threading").Event()
    fault = None
    successful_native = []
    def generate(**kwargs):
        assert GATE.stats()["active"] == 1
        assert torch.get_num_threads() == 4
        generation_event.set()
        assert kwargs["max_new_tokens"] == 32
        output=original(**kwargs)
        if fault:
            successful_native.append(fault)
            if fault == "expiry": w.clock.advance(150)
            elif fault == "consent": w.consent(image_storage=False)
            elif fault == "delete": w.images.delete(ev.session_id, ev.frame_id)
            elif fault == "authorization": w.registry.end_session(ev.session_id)
        generated=output[0][kwargs["input_ids"].shape[-1]:]
        row.update(raw_answer=provider._loaded.processor.decode(generated,skip_special_tokens=True).strip(),
            generated_tokens=int(generated.shape[-1]),input_tokens=int(kwargs["input_ids"].shape[-1]),
            image_tokens=int((kwargs["input_ids"]==provider._loaded.processor.tokenizer.convert_tokens_to_ids("<image>")).sum()))
        return output
    monkeypatch.setattr(provider._loaded.model,"generate",generate)
    data={x["id"]:x for x in json.loads((root/"backend/benchmarks/data/real_vision_evidence.json").read_text())["images"]}
    w=images_world
    monkeypatch.setattr(w.images._anonymizer,"_faces",lambda gray:[])
    def authorize(sid):
        principal=w.registry.authenticate(w.token)
        assert principal.session_id==sid and principal.role=="owner"
    try:
        cases = [(False,"office_clean",None), (False,"laptop_clean",None),
                 (True,"office_clean",None), (True,"laptop_clean",None)]
        cases += [(True,"office_clean",f) for f in ("expiry","delete","consent","authorization")]
        def fresh_frame():
            t=time.perf_counter()
            result=pipeline.process_frame(session_id=images_world.session.session_id,captured_at=utc_now(),session_active=True,
                consent=ConsentRecord(policy_version="synthetic",camera=True,recorded_at=utc_now()),
                image_bytes=(fixtures/"laptop_clean.jpg").read_bytes(),declared_mime="image/jpeg")
            return dict(total_ms=(time.perf_counter()-t)*1000, stages_ms=result.timings_ms,
                detection_status=result.evidence.provenance.detection.status,ocr_status=result.evidence.provenance.ocr.status)
        report["baseline_frame"]=fresh_frame()
        for historical,name,fault in cases:
            w.consent(image_storage=True)
            w.clock.advance(.01); ev=w.seed(); item=data[name]
            ev.ocr_lines=[]
            ev.detections=[ObjectDetection(label=d["label"],confidence=d["confidence"],bbox=BoundingBox(
                x_min=d["bbox"][0],y_min=d["bbox"][1],x_max=d["bbox"][2],y_max=d["bbox"][3])) for d in item["detections"]]
            with Image.open(fixtures/f"{name}.jpg") as im:
                im=im.convert("RGB"); im.thumbnail((512,512)); preview=im.tobytes(),im.width,im.height
            ev.provenance.processed_width,ev.provenance.processed_height=preview[1:]
            assert w.memory.refresh(ev,retention=TTL,now=w.clock())
            assert w.images.store(ev,preview)
            store=MemoryStore()
            if historical:
                w.clock.advance(30); clock=w.clock; question="Describe the scene you saw earlier."
            else:
                ev=ev.model_copy(update={"captured_at":utc_now()}); clock=utc_now; question="Describe this image briefly."
                cache.put(ev.session_id,ev.frame_id,*preview,evidence=ev)
            provider._clock=clock; provider._templates._clock=clock; store.add_frame(ev)
            service=QuestionService(store=store,vlm=provider,settings=settings,visual_memory=w.memory if historical else None,
                clock=clock,historical_images=w.images,authorize_historical_images=authorize)
            row={"fixture":name,"path":"historical" if historical else "current","fault":fault}
            worker=None
            if not historical and name == "office_clean":
                generation_event.clear()
                def background():
                    assert generation_event.wait(15)
                    from app.services.alerts.service import ProactiveAlertService, AlertPolicy
                    synthetic=ev.model_copy(deep=True)
                    synthetic.detections=[ObjectDetection(label="chair",confidence=.95,bbox=BoundingBox(x_min=.05,y_min=.05,x_max=.95,y_max=.95))]
                    alerts=ProactiveAlertService(AlertPolicy(proximity_only=True))
                    t=time.perf_counter(); events=alerts.observe_proximity(synthetic)
                    row["warning_evaluation_ms"]=(time.perf_counter()-t)*1000
                    row["warning_events"]=len(events)
                    row["concurrent_frame"]=fresh_frame()
                worker=__import__("threading").Thread(target=background)
                worker.start()
            started=time.perf_counter()
            with request_trace(ev.session_id) as trace:
                try:
                    answer=service.answer_question(QuestionCreate(session_id=ev.session_id,question_text=question,language="en"))
                except UnauthorizedError:
                    if fault != "authorization": raise
                    answer=None
            if worker:
                worker.join(30)
                assert not worker.is_alive()
                assert "concurrent_frame" in row
                report["post_generation_frame"]=fresh_frame()
            if fault:
                row.update(decision=answer.uncertainty.reason_code if answer else "authorization_denied",
                    outcome=trace["generation_outcome"], model_generation_ms=trace["model_generation_ms"],
                    successful_generation_revalidated=bool((answer is None or answer.uncertainty.reason_code == "historical_image_invalidated") and trace["model_generation_ms"] < 6000))
                assert fault in successful_native
                assert answer is None or answer.uncertainty.reason_code != "historical_model_answer"
                assert torch.get_num_threads()==report["threads_after_full_load"]
                row.update(native_generation_completed=True,returned_generation=False,threads_restored=torch.get_num_threads())
                report["rows"].append(row)
                (root/"docs/results/phase8f-validation.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
                continue
            row.update(seconds=trace["total_question_ms"]/1000,decision=answer.uncertainty.reason_code,answer=answer.answer_text,
                source=trace["answer_source"],outcome=trace["generation_outcome"],threads_restored=torch.get_num_threads())
            assert trace["generation_threads"]==4
            assert trace["generation_restored_threads"]==report["threads_after_full_load"]
            if answer.uncertainty.reason_code in ("model_answer","historical_model_answer"):
                assert answer.evidence_refs[0].frame_id==ev.frame_id
                assert answer.evidence_refs[0].captured_at==ev.captured_at
            report["rows"].append(row)
            report["peak_process_mib"]=peak_rss_bytes()/1048576
            (root/"docs/results/phase8f-validation.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
            print(json.dumps(row),flush=True)
        report["accepted_generation_count"]=sum(r.get("outcome")=="accepted" for r in report["rows"])
        report["acceptance_status"]="pass" if all(any(r["path"]==path and r.get("outcome")=="accepted" for r in report["rows"]) for path in ("current","historical")) else "failed_no_accepted_current_and_historical_pair"
        (root/"docs/results/phase8f-validation.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        assert any(r["path"]=="current" and r.get("decision")=="model_answer" for r in report["rows"])
        assert any(r["path"]=="historical" and r.get("decision")=="historical_model_answer" for r in report["rows"])
        assert all(r["threads_restored"]==report["threads_after_full_load"] for r in report["rows"])
    finally:
        provider.close(); vision._close_providers(pipeline)
        if pipeline.executor: pipeline.executor.shutdown()
