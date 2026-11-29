"""Contextual claims, exact capture selection and runtime observability."""
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.evidence import BoundingBox, ObjectDetection
from app.schemas.questions import QuestionCreate
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.grounding.evidence import select_evidence
from app.services.questions.diagnostics import request_trace
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.contextual_grounding import build_visual_claims, verify_contextual_description
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.historical_scene import is_current_scene_question
from app.services.vlm.smol_vlm_grounding import DEFAULT_GATE_POLICY
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.fixtures.evidence import sample_pipeline_evidence
from tests.test_historical_smolvlm import historical  # noqa: F401


def scene(now):
    ev = sample_pipeline_evidence(frame_id=uuid4(), captured_at=now)
    ev.ocr_lines = []
    ev.provenance.processed_width = ev.provenance.processed_height = 100
    ev.detections = [
        ObjectDetection(label="cup", confidence=.95, bbox=BoundingBox(x_min=.05, y_min=.2, x_max=.4, y_max=.8)),
        ObjectDetection(label="laptop", confidence=.9, bbox=BoundingBox(x_min=.55, y_min=.2, x_max=.95, y_max=.8)),
    ]
    import numpy as np
    pixels = np.full((100, 100, 3), 110, dtype=np.uint8)
    pixels[20:80, 5:40] = (200, 10, 10)
    return ev, pixels.tobytes()


@pytest.mark.parametrize("q", ["Describe what you are seeing", "Describe what you see", "Describe the scene",
    "What is happening?", "Tell me about this image", "What am I looking at?", "Describe what is on the desk"])
def test_scene_intent_has_no_phrase_allowlist(q):
    assert is_current_scene_question(q, "en")


@pytest.mark.parametrize("q", ["Is there a cup?", "Describe this image and count cups", "Describe the text",
    "What room number is this?", "Is the path safe?", "Describe what is near the cup", "What color is it?"])
@pytest.mark.parametrize("selective", [False, True])
def test_protected_routes_stay_deterministic(fake_clock, q, selective):
    ev, _ = scene(fake_clock())
    store = MemoryStore(); store.add_frame(ev)
    def forbidden(*a, **k): pytest.fail("protected route called generation")
    p = SmolVlmProvider(Path("unused"), clock=fake_clock, inferencer=forbidden)
    svc = QuestionService(store=store, vlm=p, clock=fake_clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="local_smol", SMOL_VLM_SELECTIVE_SCENES_ENABLED=selective))
    assert svc.answer_question(QuestionCreate(session_id=ev.session_id, question_text=q, language="en")).generation_status == "not_requested"
    assert not is_current_scene_question(q, "en")


@pytest.mark.parametrize("answer,valid", [
    ("In the image, a red cup is left of a laptop.", True),
    ("In this image, a laptop is right of the red cup.", True),
    ("There is a red cup and a laptop.", True),
    ("A cup is red.", True),
    ("A blue cup.", False), ("A red laptop.", False),
    ("In the image, a cup is right of a laptop.", False),
    ("A cup is left of a laptop.", False),
    ("In the image, a cup is behind a laptop.", False),
    ("A wooden cup.", False), ("A cup on a desk.", False),
    ("A cup is falling.", False), ("A kitchen with a cup.", False),
    ("A cup and a laptop are safe.", False), ("A person named Sam holds a cup.", False),
    ("A cup is not red.", False), ("A cup and", False), ("Two cups.", False),
    ("A cup in a laptop.", False), ("A cup, then turn left.", False),
])
def test_entire_claim_binding_and_unsupported_language(fake_clock, answer, valid):
    ev, rgb = scene(fake_clock())
    frame = EvidenceFrame.from_frame_evidence(ev)
    claims = build_visual_claims(frame, rgb=rgb, width=100, height=100)
    selection = select_evidence([frame], intent="scene", now=fake_clock())
    assert (verify_contextual_description(answer, selection, DEFAULT_GATE_POLICY, claims) is None) is valid


@pytest.mark.parametrize("fault", ["mixed", "small", "overlap", "duplicate", "quality", "weak", "boundary"])
def test_color_abstains_on_ambiguous_regions(fake_clock, fault):
    import numpy as np
    ev, rgb = scene(fake_clock())
    if fault == "mixed":
        px = np.frombuffer(rgb, dtype=np.uint8).reshape(100, 100, 3).copy()
        px[20:80, 20:40] = (10, 10, 200); rgb = px.tobytes()
    elif fault == "small":
        ev.detections[0].bbox.x_max = .1
    elif fault == "overlap":
        ev.detections[1].bbox = ev.detections[0].bbox.model_copy()
    elif fault == "duplicate":
        ev.detections.append(ev.detections[0].model_copy())
    elif fault == "quality": ev.provenance.quality_issues = ["image_blurry"]
    elif fault == "weak": ev.detections[0].confidence = .69
    else:
        rgb = bytes((200, 145, 10))*10000
    assert "cup" not in build_visual_claims(EvidenceFrame.from_frame_evidence(ev), rgb=rgb, width=100, height=100).colors


@pytest.mark.parametrize("fault", ["missing", "mismatch", "stale", "weak", "poor"])
def test_selects_next_fresh_reliable_exact_pair(fake_clock, monkeypatch, fault):
    from app.services.vlm import smol_vlm_provider as module
    good, rgb = scene(fake_clock()-timedelta(seconds=2))
    bad = good.model_copy(deep=True, update={"frame_id": uuid4(), "captured_at": fake_clock()})
    cache = EphemeralVlmFrameCache()
    cache.put(good.session_id, good.frame_id, rgb, 100, 100, evidence=good)
    if fault == "stale": bad.captured_at = fake_clock()-timedelta(seconds=9)
    if fault == "weak":
        for d in bad.detections: d.confidence = .69
    if fault == "poor": bad.provenance.quality_issues = ["severe_blur"]
    if fault != "missing": cache.put(bad.session_id, bad.frame_id, rgb, 100, 100, evidence=bad.model_copy(deep=True))
    if fault == "mismatch": bad.detections[0].confidence = .99
    p = SmolVlmProvider(Path("unused"), clock=fake_clock, image_cache=cache)
    p._loaded = object()
    monkeypatch.setattr(module, "run_smol_vlm_inference", lambda *a, **k: ("In the image, a red cup is left of a laptop.", "medium"))
    answer = p.generate_answer(QuestionContext(session_id=good.session_id, question_text="Describe what you see",
        language="en", evidence_frames=[EvidenceFrame.from_frame_evidence(e) for e in [bad, good]]))
    assert answer.uncertainty.reason_code == "model_answer"
    assert answer.answer_text == "In the image, a red cup is left of a laptop."
    assert answer.evidence_refs[0].frame_id == good.frame_id


def test_exact_subreason_persisted_and_no_pixels_logged(fake_clock):
    ev, _ = scene(fake_clock()-timedelta(seconds=9))
    store = MemoryStore(); store.add_frame(ev)
    p = SmolVlmProvider(Path("unused"), clock=fake_clock)
    svc = QuestionService(store=store, vlm=p, clock=fake_clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="local_smol", SMOL_VLM_SELECTIVE_SCENES_ENABLED=True))
    with request_trace(ev.session_id) as trace:
        answer = svc.answer_question(QuestionCreate(session_id=ev.session_id, question_text="Describe what you see", language="en"))
    assert answer.fallback_reason == "vlm_unavailable"
    assert answer.generation_eligibility_reason == "insufficient_freshness_budget"
    assert store.list_history(ev.session_id).items[0].generation_eligibility_reason == "insufficient_freshness_budget"
    assert not any(key in trace for key in ("rgb", "question_text", "answer_text", "visual_claims"))


@pytest.mark.parametrize("fault", ["weak", "poor", "missing", "metadata", "foreign", "corrupt"])
def test_history_tries_next_authorized_retained_candidate(historical, fault):
    w = historical
    first = w.ev.model_copy(deep=True, update={"frame_id": uuid4(), "captured_at": w.ev.captured_at+timedelta(seconds=1)})
    if fault == "weak": first.detections[0].confidence = .69
    if fault == "poor": first.provenance.quality_issues = ["image_blurry"]
    first_snapshot = replace(w.snapshot, evidence=first)
    if fault == "metadata":
        changed = first.model_copy(deep=True)
        changed.detections[0].confidence = .96
        first_snapshot = replace(first_snapshot, evidence=changed)
    if fault == "foreign": first_snapshot = replace(first_snapshot, evidence=first.model_copy(update={"session_id": uuid4()}))
    if fault == "corrupt": first_snapshot = replace(first_snapshot, jpeg=b"bad")
    w.images.read_snapshot = lambda sid, fid, at: (None if fault == "missing" else first_snapshot) if fid == first.frame_id else w.snapshot
    w.context.evidence_frames.insert(0, EvidenceFrame.from_frame_evidence(first))
    w.context.retrieved_frame_ids.insert(0, first.frame_id)
    result = w.ask()
    assert result.uncertainty.reason_code == "historical_model_answer"
    assert result.evidence_refs[0].frame_id == w.ev.frame_id
    assert len(w.args) == 1  # selection retry, never multiple model calls


def test_readiness_reports_real_load_failure_then_recovery(tmp_path, monkeypatch):
    from app.services.vlm import smol_vlm_provider as module
    p = SmolVlmProvider(tmp_path)
    assert p.readiness()["state"] == "not_loaded"
    p.warmup()
    assert p.readiness()["state"] == "unavailable"
    assert p.readiness()["reason"] == "model_load_failed"
    (tmp_path/"config.json").write_text('{"model_type":"idefics3"}')
    (tmp_path/"model.safetensors").write_bytes(b"test")
    monkeypatch.setattr(module, "load_smol_vlm", lambda *a, **k: object())
    p.warmup()
    assert p.readiness() == dict(provider="local_smol", state="ready", reason=None, worker_busy=False)
    monkeypatch.setattr(module, "unload_smol_vlm", lambda *a: None)
    p.close()
    assert p.readiness()["state"] == "not_loaded"


def test_capabilities_inspects_without_loading(fake_clock, monkeypatch):
    from fastapi import FastAPI, Request
    from app.api.v1 import capabilities
    p = SmolVlmProvider(Path("unused"), clock=fake_clock)
    monkeypatch.setattr(capabilities, "get_vlm_provider_optional", lambda: p)
    result = capabilities.get_capabilities(Request({"type": "http", "app": FastAPI()}),
        Settings(_env_file=None, VLM_PROVIDER="local_smol"), None, None)
    assert result.vision_language_model.state == "not_loaded"
    assert "unused" not in result.model_dump_json()
    assert not result.generation_worker_busy


def test_worker_busy_state_clears_after_failure(fake_clock):
    ev, _ = scene(fake_clock())
    def run(*a, **k):
        assert p.readiness()["worker_busy"]
        raise TimeoutError()
    p = SmolVlmProvider(Path("unused"), clock=fake_clock, inferencer=run)
    answer = p.generate_answer(QuestionContext(session_id=ev.session_id, question_text="Describe the scene",
        language="en", evidence_frames=[EvidenceFrame.from_frame_evidence(ev)]))
    assert answer.used_fallback
    assert not p.readiness()["worker_busy"]


def test_no_authorization_bypass_while_trying_later_history(historical):
    from app.core.exceptions import UnauthorizedError
    w = historical
    calls = []
    def denied(sid):
        calls.append(sid)
        if len(calls) == 2: raise UnauthorizedError("revoked")
    with pytest.raises(UnauthorizedError):
        w.provider.generate_historical_scene(w.context, images=w.images, authorize=denied, memory=w.memory)
    assert not w.args
    assert not w.provider.readiness()["worker_busy"]


def test_scene_change_during_verification_cannot_return_claims(fake_clock, monkeypatch):
    from app.services.vlm import smol_vlm_provider as module
    ev, rgb = scene(fake_clock())
    cache = EphemeralVlmFrameCache()
    cache.put(ev.session_id, ev.frame_id, rgb, 100, 100, evidence=ev)
    p = SmolVlmProvider(Path("unused"), clock=fake_clock, image_cache=cache)
    p._loaded = object()
    monkeypatch.setattr(module, "run_smol_vlm_inference", lambda *a, **k: ("A cup.", "medium"))
    def invalidate(*a, **k):
        cache.forget_session(ev.session_id)
        return None
    monkeypatch.setattr(module, "verify_contextual_description", invalidate)
    answer = p.generate_answer(QuestionContext(session_id=ev.session_id, question_text="Describe the scene",
        language="en", evidence_frames=[EvidenceFrame.from_frame_evidence(ev)]))
    assert answer.used_fallback and not answer.evidence_refs
    assert answer.uncertainty.reason_code == "no_current_evidence"


def test_historical_storage_error_keeps_precise_subreason(historical):
    w = historical
    def broken(*a): raise OSError("private details must not enter API or logs")
    w.images.read_snapshot = broken
    with request_trace(w.ev.session_id) as trace:
        answer = w.ask()
    assert answer.uncertainty.reason_code == "historical_image_storage_error"
    assert trace["historical_image_detail"] == "storage_read_error"
    assert "private details" not in str(trace)
