"""Phase 8F.4 paired offline comparison; no camera/DB writes.

Run from repository root with the existing demo Python. Historical storage is
an in-memory authorized synthetic snapshot; PostgreSQL privacy is tested separately.
The report distinguishes actual accepted value from native output after timeout.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from uuid import uuid4
from datetime import timedelta

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"backend"))
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                  OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")

from app.config import Settings
from app.core.datetime_utils import utc_now
from app.schemas.questions import QuestionCreate
from app.schemas.sessions import ConsentRecord
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.questions.diagnostics import request_trace
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from app.services.storage.private_images import RetainedImageSnapshot
from app.services.vision.factory import VisionRuntime
from app.services.vision.image_anonymizer import LocalImageAnonymizer
from app.services.vlm.contextual_grounding import build_visual_claims
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from app.services.vlm.historical_scene import _decode
import torch


def main():
    stable = ROOT/"scripts/start-viewsense-postgres.cmd"
    before_hash = hashlib.sha256(stable.read_bytes()).hexdigest()
    settings = Settings(_env_file=None, APP_ENV="test", VLM_PROVIDER="local_smol",
        VISION_DETECTOR="yolo_onnx", VISION_DETECTOR_MODEL_PATH="C:/viewsense-models/yolo-world/yolo-world-s.onnx",
        VISION_DEVICE="cpu", VISION_THREADS=1, VISION_OCR="none", EMBEDDING_PROVIDER="none",
        SMOL_VLM_SELECTIVE_SCENES_ENABLED=True, SMOL_VLM_HISTORICAL_SCENES_ENABLED=True,
        SMOL_VLM_MAX_NEW_TOKENS=32, SMOL_VLM_FOUR_THREAD_SCOPE_ENABLED=True)
    pipeline = VisionRuntime(settings).pipeline()
    cache = EphemeralVlmFrameCache()
    provider = SmolVlmProvider(Path("C:/viewsense-models/smolvlm-256m-instruct"),
        image_cache=cache, max_new_tokens=32, four_thread_scope=True)
    provider.warmup()
    report = {"model_readiness": provider.readiness(), "baseline_threads": torch.get_num_threads(),
              "scope_threads": 4, "deadline_seconds": 6, "max_new_tokens": 32,
              "scope": "offline synthetic public fixtures; real YOLO and SmolVLM; no STT/OCR/embedding contention",
              "rows": []}
    if report["model_readiness"]["state"] != "ready":
        raise RuntimeError("existing local model could not load")
    native = {}
    original_generate = provider._loaded.model.generate
    def measured_generate(**kwargs):
        started = time.perf_counter()
        output = original_generate(**kwargs)
        native["native_ms"] = round((time.perf_counter()-started)*1000, 2)
        n = int(kwargs["input_ids"].shape[-1])
        native["native_generated_text"] = provider._loaded.processor.decode(output[0][n:], skip_special_tokens=True).strip()
        native["generated_tokens"] = int(output[0][n:].shape[-1])
        return output
    provider._loaded.model.generate = measured_generate
    anonymizer = LocalImageAnonymizer()
    try:
        for fixture in ("office_clean", "laptop_clean", "bottle_cup_clean"):
            path = ROOT/"backend/benchmarks/fixtures/real"/(fixture+".jpg")
            sid = uuid4(); captured = utc_now()
            result = pipeline.process_frame(session_id=sid, captured_at=captured, session_active=True,
                consent=ConsentRecord(policy_version="offline-public-fixture", camera=True, recorded_at=captured),
                image_bytes=path.read_bytes(), declared_mime="image/jpeg", run_ocr=False)
            ev = result.evidence
            if ev is None or result.preview_rgb is None:
                report["rows"].append({"fixture": fixture, "decision": "pipeline_unavailable"})
                continue
            rgb, width, height = result.preview_rgb
            cache.put(sid, ev.frame_id, rgb, width, height, evidence=ev)
            for route in ("current", "historical"):
                question = "Describe what you see." if route == "current" else "Describe the scene you saw earlier."
                context = QuestionContext(session_id=sid, question_text=question, language="en",
                    evidence_frames=[EvidenceFrame.from_frame_evidence(ev)], retrieved_frame_ids=[ev.frame_id])
                row = {"fixture": path.stem, "route": route, "quality": list(result.quality_issues),
                    "detections": [{"label": d.label, "confidence": d.confidence} for d in ev.detections]}
                clock = utc_now if route == "current" else lambda: ev.captured_at+timedelta(seconds=30)
                provider._templates._clock = clock
                baseline = GroundedTemplateProvider(clock=clock).generate_answer(context).answer_text
                native.clear(); started = time.perf_counter()
                with request_trace(sid) as trace:
                    if route == "current":
                        provider._clock = utc_now
                        store = MemoryStore(); store.add_frame(ev)
                        answer = QuestionService(store=store, vlm=provider, settings=settings).answer_question(
                            QuestionCreate(session_id=sid, question_text=question, language="en"))
                        facts = build_visual_claims(context.evidence_frames[0], rgb=rgb, width=width, height=height)
                    else:
                        jpeg = anonymizer.anonymize(ev, (rgb, width, height))
                        if jpeg is None:
                            row.update(decision="anonymization_rejected", baseline=baseline)
                            report["rows"].append(row)
                            continue
                        snapshot = RetainedImageSnapshot(jpeg, ev, uuid4())
                        provider._clock = clock
                        answer = provider.generate_historical_scene(context,
                            images=SimpleNamespace(read_snapshot=lambda *a: snapshot), authorize=lambda sid: None,
                            memory=SimpleNamespace(fetch_observations=lambda *a: [ev]))
                        pixels, w, h = _decode(jpeg)
                        facts = build_visual_claims(context.evidence_frames[0], rgb=pixels, width=w, height=h)
                accepted = trace["generation_outcome"] in ("accepted", "partial_verified")
                # Only retained output is verified; rejected native text is never
                # counted. This measures explicit facts, not novelty over baseline.
                text = answer.answer_text.lower()
                added = accepted and (any(color in text for color in facts.colors.values())
                    or any(rel in text for _, rel, _ in facts.relations))
                row.update(native, baseline=baseline, answer=answer.answer_text,
                    accepted=accepted, additional_context=bool(added), outcome=trace["generation_outcome"], source=trace["answer_source"],
                    decision=answer.uncertainty.reason_code, detail=trace.get("smolvlm_detail"),
                    eligibility=trace.get("generation_eligibility_reason"), facts=facts.prompt_facts(),
                    elapsed_ms=round((time.perf_counter()-started)*1000, 2),
                    threads_restored=torch.get_num_threads())
                report["rows"].append(row)
            cache.forget_session(sid)
    finally:
        provider._loaded.model.generate = original_generate
        provider.close()
    report["accepted"] = sum(bool(r.get("accepted")) for r in report["rows"])
    report["additional_context"] = sum(bool(r.get("additional_context")) for r in report["rows"])
    report["full_generation"] = sum(r.get("outcome") == "accepted" for r in report["rows"])
    report["partial_verified_enrichment"] = sum(r.get("outcome") == "partial_verified" for r in report["rows"])
    report["pure_template_fallback"] = sum(r.get("source") == "template" for r in report["rows"])
    report["verified_claim_observed"] = report["additional_context"] > 0
    report["measurement_note"] = "Explicit verified facts are counted; semantic gain over baseline requires review."
    report["stable_launcher_sha256"] = hashlib.sha256(stable.read_bytes()).hexdigest()
    assert report["stable_launcher_sha256"] == before_hash
    output = ROOT/"docs/results/phase8f4-evidence-enrichment.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"report": str(output), "accepted": report["accepted"],
                      "additional_context": report["additional_context"], "verified_claim_observed": report["verified_claim_observed"]}))


if __name__ == "__main__":
    main()
