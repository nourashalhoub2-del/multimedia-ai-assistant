"""Bounded historical descriptions, routing boundaries and output verification."""
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from PIL import Image

from app.config import Settings
from app.core.exceptions import UnauthorizedError
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.questions.diagnostics import request_trace
from app.services.storage.private_images import RetainedImageSnapshot
from app.services.vlm import historical_scene as module
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.fixtures.evidence import sample_pipeline_evidence


@pytest.mark.parametrize("question,language,expected", [
    ("Describe the scene you saw earlier.", "en", True),
    ("What did you see earlier?", "en", True),
    ("Describe the earlier scene in the last 2 minutes.", "en", True),
    ("Did you see a book before?", "en", False),
    ("Describe the chair you saw earlier.", "en", False),
    ("How many objects did you see earlier?", "en", False),
    ("What room number did you see earlier?", "en", False),
    ("What text did you read earlier?", "en", False),
    ("Describe where the bottle was beside the cup earlier.", "en", False),
    ("Was the earlier scene safe?", "en", False),
    ("Describe the first scene you saw earlier.", "en", False),
    ("Describe this scene.", "en", False),
    ("صف المشهد الذي رأيته سابقا", "ar", False),
])
def test_narrow_opt_in_scope(question, language, expected):
    assert module.is_historical_scene_question(question, language) is expected


@pytest.fixture
def historical(fake_clock, monkeypatch):
    ev = sample_pipeline_evidence(frame_id=uuid4(), captured_at=fake_clock())
    ev.ocr_lines = []
    ev.detections = [ev.detections[0].model_copy(update={"label": "chair", "confidence": .95})]
    fake_clock.advance(30)
    data = BytesIO()
    Image.new("RGB", (64, 48), (100, 120, 140)).save(data, format="JPEG")
    snapshot = RetainedImageSnapshot(data.getvalue(), ev, uuid4())
    state = SimpleNamespace(snapshot=snapshot, ev=ev, calls=[], clock=fake_clock, authorized=True)
    def read(session_id, frame_id, captured_at):
        state.calls.append((session_id, frame_id, captured_at))
        return state.snapshot
    state.images = SimpleNamespace(read_snapshot=read)
    state.memory = SimpleNamespace(fetch_observations=lambda *args: [state.ev] if state.ev else [])
    def authorize(sid):
        if not state.authorized:
            raise UnauthorizedError("revoked")
    state.authorize = authorize
    state.provider = SmolVlmProvider(Path("unused"), clock=fake_clock)
    state.provider._loaded = object()
    monkeypatch.setattr(state.provider, "_ensure_runtime", lambda: None)
    state.context = QuestionContext(session_id=ev.session_id, question_text="Describe the scene you saw earlier.",
        language="en", evidence_frames=[EvidenceFrame.from_frame_evidence(ev)], retrieved_frame_ids=[ev.frame_id])
    state.args = []
    def run(*args, **kwargs):
        state.args.append(kwargs)
        return "There is a chair.", "medium"
    monkeypatch.setattr(module, "run_smol_vlm_inference", run)
    state.ask = lambda: state.provider.generate_historical_scene(state.context,
        images=state.images, authorize=authorize, memory=state.memory)
    return state


def test_pixels_limits_citation_and_diagnostics(historical):
    w = historical
    with request_trace(w.ev.session_id) as trace:
        result = w.ask()
    assert result.uncertainty.reason_code == "historical_model_answer"
    assert result.answer_text.endswith("There is a chair.") and not result.used_fallback
    assert result.evidence_refs[0].captured_at == w.ev.captured_at
    assert result.evidence_refs[0].frame_id == w.ev.frame_id
    args = w.args[0]
    assert len(args["rgb"]) == args["width"] * args["height"] * 3
    assert args["max_new_tokens"] == 32 and args["timeout_seconds"] == 6
    assert args["detection_labels"] == ["chair"]
    assert len(w.calls) == 4 and all(c == w.calls[0] for c in w.calls)
    assert trace["generation_outcome"] == "accepted" and trace["answer_source"] == "generation"
    assert "There is a chair" not in str(trace) and "rgb" not in trace


@pytest.mark.parametrize("change", ["delete", "consent", "metadata", "pixels", "expired", "unauthorized"])
def test_invalidation_after_generation(historical, monkeypatch, change):
    w = historical
    def run(*args, **kwargs):
        if change == "delete":
            w.snapshot = None; w.ev = None
        elif change == "consent":
            w.snapshot = replace(w.snapshot, consent_id=uuid4())
        elif change == "metadata":
            w.snapshot = replace(w.snapshot, evidence=w.ev.model_copy(update={"ocr_lines": []}))
            # Change the detection snapshot even with the same capture timestamp.
            w.snapshot.evidence.detections = []
        elif change == "pixels":
            w.snapshot = replace(w.snapshot, jpeg=b"changed")
        elif change == "expired":
            w.clock.advance(150); w.snapshot = None
        else:
            w.authorized = False
        return "There is a chair.", "medium"
    monkeypatch.setattr(module, "run_smol_vlm_inference", run)
    if change == "unauthorized":
        with pytest.raises(UnauthorizedError): w.ask()
    else:
        result = w.ask()
        assert result.uncertainty.reason_code == "historical_image_invalidated"
        assert result.used_fallback
        if change in ("delete", "expired"):
            assert not result.evidence_refs


@pytest.mark.parametrize("answer", ["A chair on the left.", "A wooden chair.", "Two chairs.",
    "There is a dog.", "The path is safe.", "There is a chair and", "I'm not sure.", "Chairs.", "A chair in a chair."])
def test_unsupported_generation_is_never_a_success(historical, monkeypatch, answer):
    w = historical
    monkeypatch.setattr(module, "run_smol_vlm_inference", lambda *a, **k: (answer, "medium"))
    with request_trace(w.ev.session_id) as trace:
        result = w.ask()
    assert result.uncertainty.reason_code.startswith("historical_model_rejected:")
    assert result.used_fallback and answer not in result.answer_text
    assert trace["generation_outcome"] == "rejected" and trace["answer_source"] == "template"


@pytest.mark.parametrize("failure", [TimeoutError(), RuntimeError(), MemoryError()])
def test_inference_failures_keep_grounded_fallback(historical, monkeypatch, failure):
    def fail(*a, **k): raise failure
    monkeypatch.setattr(module, "run_smol_vlm_inference", fail)
    result = historical.ask()
    assert result.used_fallback and "historical_model_answer" != result.uncertainty.reason_code


def test_missing_mismatched_and_corrupt_images_never_generate(historical):
    w = historical
    for snapshot in [None, replace(w.snapshot, jpeg=b"bad JPEG"),
                     replace(w.snapshot, evidence=w.ev.model_copy(update={"captured_at": w.clock()}))]:
        w.snapshot = snapshot
        assert w.ask().used_fallback
    assert not w.args


def test_flag_defaults_off():
    assert not Settings(_env_file=None).smol_vlm_historical_scenes_enabled


def test_loading_invalidation_and_request_slot(historical, monkeypatch):
    w = historical
    assert w.provider._request_slot.acquire(blocking=False)
    try:
        assert w.ask().uncertainty.reason_code == "inference_busy"
    finally:
        w.provider._request_slot.release()
    monkeypatch.setattr(w.provider, "_ensure_runtime", lambda: setattr(w, "snapshot", None))
    assert w.ask().uncertainty.reason_code == "historical_image_invalidated"
    assert not w.args


@pytest.mark.parametrize("formatted", [True, False])
def test_current_generation_diagnostics_distinguish_formatting(fake_clock, formatted):
    ev = sample_pipeline_evidence(captured_at=fake_clock())
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock, format_answers=formatted,
        inferencer=lambda *a, **k: ("EXIT", [ev.frame_id], "medium"))
    with request_trace(ev.session_id) as trace:
        result = provider.generate_answer(QuestionContext(session_id=ev.session_id, question_text="What does the sign say?",
            language="en", evidence_frames=[EvidenceFrame.from_frame_evidence(ev)]))
    assert result.uncertainty.reason_code == "model_answer"
    assert trace["generation_outcome"] == "accepted"
    assert trace["answer_source"] == ("formatted_generation" if formatted else "generation")
