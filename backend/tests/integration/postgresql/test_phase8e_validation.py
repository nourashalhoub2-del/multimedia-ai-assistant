"""Final single CPU-configuration correction trial; no application changes."""
import os
import json
import re
import time
from pathlib import Path

import pytest
from tests.integration.postgresql.test_private_image_storage import images_world, TTL  # noqa: F401

pytestmark=pytest.mark.postgresql


def test_four_thread_current_and_historical_validation(images_world,monkeypatch):
    if os.environ.get("VIEWSENSE_PHASE8E")!="1": pytest.skip("final bounded experiment opt-in")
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
    from app.services.vlm import historical_scene as history,smol_vlm_provider as current
    from app.services.vlm.smol_vlm_runtime import run_smol_vlm_inference
    from app.services.inference_gate import GATE
    from benchmarks.sysinfo import peak_rss_bytes

    root=Path(__file__).resolve().parents[4]; fixtures=root/"backend/benchmarks/fixtures/real"
    values={}
    for line in (root/"scripts/start-viewsense-postgres.cmd").read_text().splitlines():
        m=re.fullmatch(r'set "([^=]+)=(.*)"',line)
        if m: values[m[1]]=m[2]
    values.update(VLM_PROVIDER="local_smol",SMOL_VLM_HISTORICAL_SCENES_ENABLED=True,PRIVATE_IMAGE_STORAGE_ENABLED=True,
        VISION_OCR_SECONDARY_REC_MODEL_DIR="D:/viewsense-models/ocr/paddlex-cache/official_models/arabic_PP-OCRv5_mobile_rec")
    settings=Settings(_env_file=None,**values)
    vision=VisionRuntime(settings); pipeline=vision.pipeline(); speech=SpeechRuntime(settings)
    now=utc_now()
    pipeline.process_frame(session_id=images_world.session.session_id,captured_at=now,session_active=True,
        consent=ConsentRecord(policy_version="synthetic",camera=True,recorded_at=now),
        image_bytes=(fixtures/"exit_sign_clean.jpg").read_bytes(),declared_mime="image/jpeg")
    speech.providers()
    cache=EphemeralVlmFrameCache()
    provider=SmolVlmProvider(Path("C:/viewsense-models/smolvlm-256m-instruct"),image_cache=cache,grounded_arabic=True)
    provider._ensure_runtime()
    report={"threads_after_full_load":torch.get_num_threads(),"trial_threads":4,"deadline":6,"rows":[]}
    row={}
    def scoped_runtime(*a,**k):
        assert GATE.stats()["active"]==1
        previous=torch.get_num_threads(); torch.set_num_threads(4)
        row.update(effective_threads=torch.get_num_threads(),max_new_tokens=k["max_new_tokens"],timeout_seconds=k["timeout_seconds"])
        try: return run_smol_vlm_inference(*a,**k)
        finally: torch.set_num_threads(previous)
    monkeypatch.setattr(history,"run_smol_vlm_inference",scoped_runtime)
    monkeypatch.setattr(current,"run_smol_vlm_inference",scoped_runtime)
    original=provider._loaded.model.generate
    def generate(**kwargs):
        output=original(**kwargs)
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
        for historical in (False,True):
            for name in ("office_clean","laptop_clean"):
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
                row={"fixture":name,"path":"historical" if historical else "current"}
                started=time.perf_counter()
                with request_trace(ev.session_id) as trace:
                    answer=service.answer_question(QuestionCreate(session_id=ev.session_id,question_text=question,language="en"))
                row.update(seconds=time.perf_counter()-started,decision=answer.uncertainty.reason_code,answer=answer.answer_text,
                    source=trace["answer_source"],outcome=trace["generation_outcome"],threads_restored=torch.get_num_threads())
                assert row["max_new_tokens"]==32 and row["timeout_seconds"]==6
                if answer.uncertainty.reason_code in ("model_answer","historical_model_answer"):
                    assert answer.evidence_refs[0].frame_id==ev.frame_id
                    assert answer.evidence_refs[0].captured_at==ev.captured_at
                report["rows"].append(row)
                report["peak_process_mib"]=peak_rss_bytes()/1048576
                (root/"docs/results/phase8e-current-historical.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
                print(json.dumps(row),flush=True)
        assert any(r["path"]=="current" and r["decision"]=="model_answer" for r in report["rows"])
        assert any(r["path"]=="historical" and r["decision"]=="historical_model_answer" for r in report["rows"])
        assert all(r["threads_restored"]==report["threads_after_full_load"] for r in report["rows"])
    finally:
        provider.close(); vision._close_providers(pipeline)
        if pipeline.executor: pipeline.executor.shutdown()
