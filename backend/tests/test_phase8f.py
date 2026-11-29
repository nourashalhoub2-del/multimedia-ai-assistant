"""Scope cleanup and selective routes; controlled outputs are not real success."""
import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.inference_gate import GATE, heavy_inference
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.historical_scene import is_current_scene_question
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from app.services.vlm.smol_vlm_runtime import scoped_generation_threads
from tests.fixtures.evidence import sample_pipeline_evidence
from tests.test_historical_smolvlm import historical  # noqa: F401


@pytest.mark.parametrize("error", [None, TimeoutError, RuntimeError, asyncio.CancelledError, KeyboardInterrupt])
def test_scope_restores_inside_gate(monkeypatch, error):
    state = SimpleNamespace(threads=10)
    def set_threads(n):
        assert GATE.stats()["active"] == 1
        state.threads = n
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(get_num_threads=lambda: state.threads, set_num_threads=set_threads))
    try:
        with heavy_inference("vlm"):
            with scoped_generation_threads(True):
                assert state.threads == 4
                if error: raise error()
    except BaseException as exc:
        assert error and isinstance(exc, error)
    assert state.threads == 10
    assert GATE.stats()["active"] == 0


def test_default_does_not_touch_torch(monkeypatch):
    monkeypatch.setitem(sys.modules, "torch", None)
    assert not Settings(_env_file=None).smol_vlm_four_thread_scope_enabled
    assert not Settings(_env_file=None).smol_vlm_selective_scenes_enabled
    with scoped_generation_threads(False): pass


@pytest.mark.parametrize("question,language,eligible", [
    ("Describe this image briefly.", "en", True),
    ("Describe the scene.", "en", True),
    ("Describe this image and count chairs.", "en", False),
    ("Describe this image.", "ar", False),
    ("Is it safe to walk?", "en", False),
    ("What room number is this?", "en", False),
])
def test_current_scope(question, language, eligible):
    assert is_current_scene_question(question, language) is eligible


@pytest.mark.parametrize("question,language", [
    ("What does the sign say?", "en"), ("How many chairs?", "en"),
    ("Do you see a chair?", "en"), ("What room number is this?", "en"),
    ("Is it safe to walk?", "en"), ("صف المشهد", "ar"),
])
def test_demo_deterministic_routes(fake_clock, question, language):
    ev = sample_pipeline_evidence(captured_at=fake_clock())
    store = MemoryStore(); store.add_frame(ev)
    def forbidden(*a, **kw): pytest.fail("deterministic route invoked model")
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock, inferencer=forbidden)
    service = QuestionService(store=store, vlm=provider, clock=fake_clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="local_smol", SMOL_VLM_SELECTIVE_SCENES_ENABLED=True,
                          ARABIC_ANSWER_DRAFT_ENABLED=True))
    answer = service.answer_question(QuestionCreate(session_id=ev.session_id, question_text=question, language=language))
    assert answer.answer_source in (None, "template")
    assert answer.generation_status != "accepted"


@pytest.mark.parametrize("text,source,outcome", [
    ("There is a door.", "generation", "accepted"),
    ("There is a dog.", "template", "rejected"),
])
def test_response_and_history_keep_actual_provenance(fake_clock, text, source, outcome):
    ev = sample_pipeline_evidence(captured_at=fake_clock())
    store = MemoryStore(); store.add_frame(ev)
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock,
        inferencer=lambda *a, **k: (text, [ev.frame_id], "medium"))
    service = QuestionService(store=store, vlm=provider, clock=fake_clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="local_smol"))
    answer = service.answer_question(QuestionCreate(session_id=ev.session_id,
        question_text="Describe what you see.", language="en"))
    assert answer.answer_source == source and answer.generation_status == outcome
    saved = store.list_history(ev.session_id).items[0]
    assert saved.answer_source == source and saved.generation_status == outcome
    assert bool(answer.fallback_reason) == (outcome == "rejected")


@pytest.mark.parametrize("error", [None, TimeoutError, RuntimeError, asyncio.CancelledError])
def test_provider_scope_and_request_slot_cleanup(fake_clock, monkeypatch, error):
    from app.schemas.vlm import QuestionContext, EvidenceFrame
    ev = sample_pipeline_evidence(captured_at=fake_clock())
    state = SimpleNamespace(threads=10)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(get_num_threads=lambda: state.threads,
        set_num_threads=lambda n: setattr(state, "threads", n)))
    def run(*a, **kw):
        assert GATE.stats()["active"] == 1 and state.threads == 4
        if error: raise error()
        return "EXIT", [ev.frame_id], "medium"
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock, inferencer=run, four_thread_scope=True)
    context = QuestionContext(session_id=ev.session_id, question_text="What does the sign say?", language="en",
                              evidence_frames=[EvidenceFrame.from_frame_evidence(ev)])
    try:
        provider.generate_answer(context)
    except asyncio.CancelledError:
        assert error is asyncio.CancelledError
    assert state.threads == 10 and GATE.stats()["active"] == 0
    assert provider._request_slot.acquire(blocking=False)
    provider._request_slot.release()


@pytest.mark.parametrize("change", ["expiry", "consent", "delete", "authorization"])
def test_successful_historical_output_revalidated_in_scope(historical, monkeypatch, change):
    from dataclasses import replace
    from app.core.exceptions import UnauthorizedError
    from app.services.vlm import historical_scene
    w = historical
    state = SimpleNamespace(threads=10)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(get_num_threads=lambda: state.threads,
        set_num_threads=lambda n: setattr(state, "threads", n)))
    w.provider._four_thread_scope = True
    def run(*a, **kw):
        assert state.threads == 4 and GATE.stats()["active"] == 1
        if change == "expiry": w.clock.advance(150); w.snapshot = None
        elif change == "consent": w.snapshot = replace(w.snapshot, consent_id="revoked")
        elif change == "delete": w.snapshot = None; w.ev = None
        else: w.authorized = False
        return "There is a chair.", "medium"
    monkeypatch.setattr(historical_scene, "run_smol_vlm_inference", run)
    if change == "authorization":
        with pytest.raises(UnauthorizedError): w.ask()
    else:
        result = w.ask()
        assert result.used_fallback and result.uncertainty.reason_code == "historical_image_invalidated"
        if change in ("expiry", "delete"): assert not result.evidence_refs
    assert state.threads == 10 and GATE.stats()["active"] == 0


def test_await_cancellation_keeps_worker_scope_until_native_exit(monkeypatch):
    import threading
    entered, release, done = (threading.Event() for _ in range(3))
    state = SimpleNamespace(threads=10)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(get_num_threads=lambda: state.threads,
        set_num_threads=lambda n: setattr(state, "threads", n)))
    def worker():
        try:
            with heavy_inference("vlm"):
                with scoped_generation_threads(True):
                    entered.set()
                    assert release.wait(5)
        finally:
            done.set()
    async def scenario():
        task = asyncio.create_task(asyncio.to_thread(worker))
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError): await task
            assert state.threads == 4 and GATE.stats()["active"] == 1
        finally:
            release.set()
            assert await asyncio.to_thread(done.wait, 2)
    asyncio.run(scenario())
    assert state.threads == 10 and GATE.stats()["active"] == 0


def test_current_preview_deletion_after_success_has_no_citations(fake_clock, monkeypatch):
    from app.schemas.vlm import QuestionContext, EvidenceFrame
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm import smol_vlm_provider as current
    ev = sample_pipeline_evidence(captured_at=fake_clock())
    cache = EphemeralVlmFrameCache()
    cache.put(ev.session_id, ev.frame_id, b"\0" * (16*16*3), 16, 16, evidence=ev)
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock, image_cache=cache)
    provider._loaded = object()
    monkeypatch.setattr(provider, "_ensure_runtime", lambda: None)
    def run(*a, **kw):
        cache.forget_session(ev.session_id)
        return "EXIT", "medium"
    monkeypatch.setattr(current, "run_smol_vlm_inference", run)
    answer = provider.generate_answer(QuestionContext(session_id=ev.session_id,
        question_text="What does the sign say?", language="en",
        evidence_frames=[EvidenceFrame.from_frame_evidence(ev)]))
    assert not answer.evidence_refs
    assert answer.uncertainty.reason_code == "no_current_evidence"
