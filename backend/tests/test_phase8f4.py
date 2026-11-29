"""Evidence preservation and conservative sentence-level enrichment."""
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.grounding.evidence import select_evidence
from app.services.questions.diagnostics import request_trace
from app.services.vlm.contextual_grounding import build_visual_claims, verified_enrichment
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.smol_vlm_grounding import DEFAULT_GATE_POLICY
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.test_phase8f3 import scene
from tests.test_historical_smolvlm import historical  # noqa: F401


@pytest.mark.parametrize("text,expected", [
    ("A cup is red. A wooden laptop.", "A cup is red."),
    ("A wooden laptop. In the image, a cup is left of a laptop.",
     "In the image, a cup is left of a laptop."),
    ("A cup. A wooden laptop.", None),
    ("A red cup on a wooden table.", None),
    ("A cup is not red.", None),
    ("A cup is red and a laptop is wooden.", None),
    ("In the image, a laptop. A cup is left of a laptop.", None),
    ("A laptop. It is red.", None),
    ("A cup is red", None),
    ("A cup might be red.", None),
    ("A cup is red if a laptop is wooden.", None),
    ("A cup and a laptop are red.", None),
])
def test_only_independent_complete_useful_sentences(fake_clock, text, expected):
    ev, rgb = scene(fake_clock())
    frame = EvidenceFrame.from_frame_evidence(ev)
    selection = select_evidence([frame], intent="scene", now=fake_clock())
    claims = build_visual_claims(frame, rgb=rgb, width=100, height=100)
    assert verified_enrichment(text, selection, DEFAULT_GATE_POLICY, claims) == expected


def current(fake_clock, monkeypatch, text, level="medium", action=lambda: None):
    from app.services.vlm import smol_vlm_provider as module
    ev, rgb = scene(fake_clock())
    cache = EphemeralVlmFrameCache()
    cache.put(ev.session_id, ev.frame_id, rgb, 100, 100, evidence=ev)
    p = SmolVlmProvider(Path("unused"), clock=fake_clock, image_cache=cache)
    p._loaded = object()
    def run(*a, **k):
        action()
        return text, level
    monkeypatch.setattr(module, "run_smol_vlm_inference", run)
    context = QuestionContext(session_id=ev.session_id, question_text="Describe what you see.",
        language="en", evidence_frames=[EvidenceFrame.from_frame_evidence(ev)])
    return p, context, cache, ev, rgb


@pytest.mark.parametrize("level,outcome", [("medium", "partial_verified"), ("high", "rejected")])
def test_current_partial_and_uncertainty(fake_clock, monkeypatch, level, outcome):
    p, ctx, _, ev, _ = current(fake_clock, monkeypatch, "A cup is red. A wooden laptop.", level)
    with request_trace(ev.session_id) as trace:
        answer = p.generate_answer(ctx)
    assert trace["generation_outcome"] == outcome
    assert "wooden" not in answer.answer_text
    assert ("A cup is red." in answer.answer_text) == (level == "medium")
    assert answer.evidence_refs[0].frame_id == ev.frame_id
    assert not any(k in trace for k in ("rgb", "answer_text", "visual_claims"))


def test_timeout_keeps_valid_grounding(fake_clock, monkeypatch):
    p, ctx, _, ev, _ = current(fake_clock, monkeypatch, "unused")
    def timeout(*a):
        fake_clock.advance(6)
        raise TimeoutError()
    monkeypatch.setattr(p, "_run_model", timeout)
    result = p.generate_answer(ctx)
    assert result.evidence_refs[0].frame_id == ev.frame_id
    assert "cup" in result.answer_text and result.uncertainty.level == "medium"


@pytest.mark.parametrize("fresh", [False, True])
def test_expiry_retrieves_fresh_evidence_without_second_generation(fake_clock, monkeypatch, fresh):
    p, ctx, cache, ev, rgb = current(fake_clock, monkeypatch, "unused")
    def expire(*a):
        fake_clock.advance(16)
        if fresh:
            new = ev.model_copy(deep=True, update={"frame_id": uuid4(), "captured_at": fake_clock()})
            cache.put(ev.session_id, new.frame_id, rgb, 100, 100, evidence=new)
        raise TimeoutError()
    monkeypatch.setattr(p, "_run_model", expire)
    result = p.generate_answer(ctx)
    assert bool(result.evidence_refs) == fresh
    assert all(r.frame_id != ev.frame_id for r in result.evidence_refs)


def test_invalidated_capture_can_use_new_completed_capture(fake_clock, monkeypatch):
    p, ctx, cache, ev, rgb = current(fake_clock, monkeypatch, "A cup is red.")
    from app.services.vlm import smol_vlm_provider as module
    def replace_capture(*a, **k):
        cache.forget_session(ev.session_id)
        new = ev.model_copy(deep=True, update={"frame_id": uuid4(), "captured_at": fake_clock()})
        cache.put(ev.session_id, new.frame_id, rgb, 100, 100, evidence=new)
        return "A cup is red.", "medium"
    monkeypatch.setattr(module, "run_smol_vlm_inference", replace_capture)
    result = p.generate_answer(ctx)
    assert result.used_fallback and result.evidence_refs
    assert result.evidence_refs[0].frame_id != ev.frame_id
    assert "A cup is red." not in result.answer_text


@pytest.mark.parametrize("empty", [False, True])
def test_missing_current_snapshot_retrieves_cached_grounding(fake_clock, monkeypatch, empty):
    p, ctx, _, ev, _ = current(fake_clock, monkeypatch, "A cup is red.")
    old = ctx.evidence_frames[0].model_copy(update={"captured_at": fake_clock()-timedelta(seconds=16)})
    ctx = ctx.model_copy(update={"evidence_frames": [] if empty else [old]})
    def forbidden(*a): pytest.fail("retrieval fallback started another generation")
    monkeypatch.setattr(p, "_run_model", forbidden)
    result = p.generate_answer(ctx)
    assert result.used_fallback and result.evidence_refs[0].captured_at == ev.captured_at
    assert "cup" in result.answer_text and "A cup is red." not in result.answer_text


def test_historical_jpeg_partial_enrichment(historical, monkeypatch):
    from app.services.vlm import historical_scene as module
    w = historical
    # A uniform grey retained JPEG passes the existing conservative pixel test.
    from io import BytesIO
    from PIL import Image
    from dataclasses import replace
    jpeg = BytesIO(); Image.new("RGB", (100, 100), (110, 110, 110)).save(jpeg, format="JPEG")
    w.snapshot = replace(w.snapshot, jpeg=jpeg.getvalue())
    monkeypatch.setattr(module, "run_smol_vlm_inference", lambda *a, **k: (
        "A chair is grey. A wooden table.", "medium"))
    with request_trace(w.ev.session_id) as trace:
        answer = w.ask()
    assert trace["generation_outcome"] == "partial_verified"
    assert trace["answer_source"] == "verified_enrichment"
    assert "A chair is grey." in answer.answer_text and "wooden" not in answer.answer_text
    assert answer.uncertainty.level == "medium"


def test_partial_outcome_survives_api_and_history(fake_clock, monkeypatch):
    from app.config import Settings
    from app.schemas.questions import QuestionCreate
    from app.services.questions.question_service import QuestionService
    from app.services.storage.memory_store import MemoryStore
    p, ctx, _, ev, _ = current(fake_clock, monkeypatch, "A cup is red. A wooden laptop.")
    store = MemoryStore(); store.add_frame(ev)
    svc = QuestionService(store=store, vlm=p, clock=fake_clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="local_smol"))
    result = svc.answer_question(QuestionCreate(session_id=ev.session_id,
        question_text=ctx.question_text, language="en"))
    assert result.generation_status == "partial_verified"
    assert result.answer_source == "verified_enrichment"
    assert store.list_history(ev.session_id).items[0].generation_status == "partial_verified"


@pytest.mark.parametrize("fault", ["delete", "expiry", "consent"])
def test_historical_partial_cannot_bypass_privacy(historical, monkeypatch, fault):
    from app.services.vlm import historical_scene as module
    from dataclasses import replace
    from app.services.vlm.contextual_grounding import VisualClaims
    w = historical
    monkeypatch.setattr(module, "build_visual_claims", lambda *a, **k: VisualClaims(colors={"chair": "grey"}))
    def run(*a, **k):
        if fault == "delete": w.snapshot = None; w.ev = None
        elif fault == "expiry": w.clock.advance(150)
        else: w.snapshot = replace(w.snapshot, consent_id=uuid4())
        return "A chair is grey. A wooden table.", "medium"
    monkeypatch.setattr(module, "run_smol_vlm_inference", run)
    result = w.ask()
    assert result.used_fallback and "A chair is grey." not in result.answer_text
    if fault != "consent": assert not result.evidence_refs
