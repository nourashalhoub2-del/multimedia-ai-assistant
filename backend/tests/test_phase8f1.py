"""Physical phrasing, original-confidence history, and precise route diagnostics."""
from pathlib import Path
from uuid import uuid4
import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.storage.memory_store import MemoryStore
from app.services.questions.question_service import QuestionService
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.historical_scene import is_current_scene_question, is_historical_scene_question
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.fixtures.evidence import sample_pipeline_evidence
from tests.test_historical_smolvlm import historical  # noqa: F401


@pytest.mark.parametrize("question", ["Describe what is in front of me", "Describe what is on the desk",
    "What is in front of me?", "What objects can you see?"])
def test_physical_phrases_reach_generation(fake_clock, question):
    ev = sample_pipeline_evidence(captured_at=fake_clock())
    ev.detections = [ev.detections[0].model_copy(update={"label": "chair", "confidence": .95})]
    store = MemoryStore(); store.add_frame(ev)
    calls = []
    def run(*a, **k):
        calls.append(k)
        return "There is a chair.", [ev.frame_id], "medium"
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock, inferencer=run)
    service = QuestionService(store=store, vlm=provider, clock=fake_clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="local_smol", SMOL_VLM_SELECTIVE_SCENES_ENABLED=True))
    answer = service.answer_question(QuestionCreate(session_id=ev.session_id, question_text=question, language="en"))
    assert len(calls) == 1
    assert answer.generation_status == "accepted"
    assert answer.generation_eligibility_reason == "eligible_current_scene"
    assert calls[0]["timeout_seconds"] <= 6


@pytest.mark.parametrize("q", ["Describe what is on the desk and count chairs", "Describe what text is on the desk",
    "Describe whether it is safe in front of me", "Describe what is beside the desk"])
def test_new_phrases_do_not_expand_protected_intents(q):
    assert not is_current_scene_question(q, "en")


def test_reported_transcription_already_qualifies():
    assert is_historical_scene_question("describe the sin you saw earlier", "en")


def test_capabilities_report_configured_scope_without_model_loading():
    from fastapi import FastAPI, Request
    from app.api.v1.capabilities import get_capabilities
    settings = Settings(_env_file=None, VLM_PROVIDER="local_smol",
        SMOL_VLM_SELECTIVE_SCENES_ENABLED=True, SMOL_VLM_HISTORICAL_SCENES_ENABLED=True,
        SMOL_VLM_FOUR_THREAD_SCOPE_ENABLED=True)
    result = get_capabilities(Request({"type": "http", "app": FastAPI()}), settings, None, None)
    assert result.answer_provider == "local_smol"
    assert result.generative_scene_config == dict(selective_scenes=True, historical_scenes=True, scoped_four_threads=True)


@pytest.mark.parametrize("confidence,possible", [(.40, True), (.69, True), (.70, False), (.95, False)])
def test_history_deduplicates_without_confidence_promotion(fake_clock, confidence, possible):
    frames = []
    for _ in range(3):
        ev = sample_pipeline_evidence(frame_id=uuid4(), captured_at=fake_clock())
        ev.ocr_lines = []
        ev.detections = [ev.detections[0].model_copy(update={"label": "stairs", "confidence": confidence})]
        frames.append(EvidenceFrame.from_frame_evidence(ev)); fake_clock.advance(1)
    fake_clock.advance(30)
    answer = GroundedTemplateProvider(clock=fake_clock).generate_answer(QuestionContext(
        session_id=ev.session_id, question_text="What did you see earlier?", language="en", evidence_frames=frames))
    assert answer.answer_text.count("stairs") == 1
    assert ("possibly stairs" in answer.answer_text) is possible
    assert (answer.uncertainty.level == "high") is possible
    assert len(answer.evidence_refs) == 1
    assert answer.evidence_refs[0].captured_at == frames[-1].captured_at


@pytest.mark.parametrize("reason", ["historical_image_consent_required", "historical_jpeg_not_stored",
    "historical_image_expired", "historical_capture_mismatch", "historical_image_deleted_or_blocked"])
def test_historical_unavailability_preserves_precise_reason(historical, reason):
    w = historical
    w.images.read_snapshot = lambda *a: None
    w.images.diagnose_unavailable = lambda *a, **k: reason
    answer = w.ask()
    assert answer.used_fallback and answer.uncertainty.reason_code == reason
    assert not w.args


def test_quality_and_freshness_still_block_new_phrase(fake_clock):
    ev = sample_pipeline_evidence(captured_at=fake_clock())
    ev.provenance.quality_issues = ["severe_blur"]
    store = MemoryStore(); store.add_frame(ev)
    def forbidden(*a, **k): pytest.fail("quality gate bypassed")
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock, inferencer=forbidden)
    service = QuestionService(store=store, vlm=provider, clock=fake_clock,
        settings=Settings(_env_file=None, VLM_PROVIDER="local_smol", SMOL_VLM_SELECTIVE_SCENES_ENABLED=True))
    body = QuestionCreate(session_id=ev.session_id, question_text="Describe what is in front of me", language="en")
    answer = service.answer_question(body)
    assert answer.generation_status != "accepted"
    fake_clock.advance(20)
    answer = service.answer_question(body)
    assert answer.generation_status != "accepted"
