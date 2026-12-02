"""Exact Samsung questions, using structured evidence and a stub SmolVLM only."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.evidence import (
    AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection,
)
from app.schemas.questions import QuestionCreate
from app.schemas.sessions import ConsentRecord
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.grounding.intent import classify_with_target
from app.services.questions.retrieval_router import plan_question_retrieval
from app.services.questions.question_service import QuestionService
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.smol_vlm_provider import SmolVlmProvider

NOW = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
HISTORY = ["Did you see a bottle before?", "Was there a bottle earlier?"]
SPATIAL = ["What is next to the laptop?", "Describe the objects near the laptop."]


def det(label, box=(0.2, 0.3, 0.5, 0.7), confidence=0.95):
    return ObjectDetection(label=label, confidence=confidence, bbox=BoundingBox(
        x_min=box[0], y_min=box[1], x_max=box[2], y_max=box[3]))


def frame(age, *detections, **kwargs):
    return EvidenceFrame(frame_id=uuid4(), captured_at=NOW - timedelta(seconds=age),
                         detections=list(detections), detection_status="ok", **kwargs)


@pytest.fixture(params=["grounded", "smol"])
def ask(request):
    def unexpected_model(*args, **kwargs):
        pytest.fail("History/spatial answers must use structured evidence, not free model text")

    provider = (GroundedTemplateProvider(clock=lambda: NOW) if request.param == "grounded" else
                SmolVlmProvider(Path("unused"), clock=lambda: NOW, inferencer=unexpected_model))

    def answer(question, frames, **kwargs):
        return provider.generate_answer(QuestionContext(session_id=uuid4(), language="en",
            question_text=question, evidence_frames=frames, **kwargs))
    return answer


@pytest.mark.parametrize("question", HISTORY)
def test_historical_yes_only_cites_past_target(ask, question):
    past = frame(60, det("bottle"), det("chair"))
    answer = ask(question, [frame(1, det("laptop")), past])
    assert answer.answer_text.startswith("Yes,")
    assert "bottle" in answer.answer_text
    assert "laptop" not in answer.answer_text and "chair" not in answer.answer_text
    assert [r.frame_id for r in answer.evidence_refs] == [past.frame_id]


@pytest.mark.parametrize("question", HISTORY)
def test_historical_negative_is_bounded_and_never_uses_current_bottle(ask, question):
    past = frame(60, det("chair"))
    answer = ask(question, [frame(1, det("bottle")), past])
    assert answer.answer_text.startswith("No,")
    assert "observations I checked" in answer.answer_text and "miss" in answer.answer_text
    assert [r.frame_id for r in answer.evidence_refs] == [past.frame_id]


@pytest.mark.parametrize("past", [
    [],
    [frame(60, det("bottle", confidence=0.2))],
    [frame(60, det("bottle"), quality_issues=["image_blurry"])],
])
def test_missing_or_weak_history_is_uncertain(ask, past):
    answer = ask(HISTORY[0], [frame(1, det("bottle")), *past])
    assert "not sure" in answer.answer_text
    assert answer.uncertainty.level == "high"


def test_retrieval_failure_does_not_prove_historical_absence(ask):
    answer = ask(HISTORY[0], [frame(60, det("chair"))],
                 retrieval_notes="visual_memory_query_failed")
    assert "not sure" in answer.answer_text and answer.uncertainty.level == "high"


def test_retained_low_confidence_history_is_explicitly_possible(ask):
    past = frame(60, det("bottle", confidence=0.5))
    answer = ask(HISTORY[0], [frame(1, det("laptop")), past])
    assert answer.answer_text.startswith("I may have seen a bottle")
    assert "can't confirm" in answer.answer_text
    assert answer.uncertainty.level == "high"
    assert answer.uncertainty.reason_code in ("historical_object_possible", "evidence_gate:multi_frame_question")
    assert [r.frame_id for r in answer.evidence_refs] == [past.frame_id]


def test_unrecognized_history_target_does_not_list_everything(ask):
    answer = ask("Did you see a bottleneck before?", [frame(60, det("chair"), det("bottle"))])
    assert "not sure" in answer.answer_text
    assert "chair" not in answer.answer_text and "bottle" not in answer.answer_text


def test_failed_historical_detection_is_uncertain(ask):
    past = frame(60).model_copy(update={"detection_status": "failed"})
    answer = ask(HISTORY[0], [past])
    assert "not sure" in answer.answer_text and answer.uncertainty.level == "high"


def test_explicit_history_window_excludes_older_positive(ask):
    answer = ask("Was there a bottle earlier in the last minute?",
                 [frame(120, det("bottle")), frame(30, det("chair"))])
    assert answer.answer_text.startswith("No,")
    assert len(answer.evidence_refs) == 1


def test_pinned_old_sighting_survives_current_frame_burst(ask):
    past = frame(3600, det("bottle"))
    answer = ask(HISTORY[0], [*[frame(1, det("chair")) for _ in range(20)], past],
                 retrieved_frame_ids=[past.frame_id])
    assert answer.answer_text.startswith("Yes,")
    assert [r.frame_id for r in answer.evidence_refs] == [past.frame_id]


@pytest.mark.parametrize("question", SPATIAL)
def test_spatial_only_names_supported_neighbor_in_latest_image(ask, question):
    current = frame(1, det("laptop"), det("bottle", (0.52, 0.4, 0.6, 0.65)),
                    det("chair", (0.85, 0.3, 1, 0.7)))
    answer = ask(question, [current, frame(60, det("cup"))])
    assert "bottle" in answer.answer_text and "camera image" in answer.answer_text
    assert "chair" not in answer.answer_text and "cup" not in answer.answer_text
    assert "metre" not in answer.answer_text and "meter" not in answer.answer_text
    assert [r.frame_id for r in answer.evidence_refs] == [current.frame_id]


@pytest.mark.parametrize("frames", [
    [frame(1, det("laptop"))],
    [frame(1, det("bottle"))],
    [frame(60, det("laptop"), det("bottle", (0.52, 0.4, 0.6, 0.65)))],
    [frame(1, det("laptop")), frame(2, det("bottle", (0.52, 0.4, 0.6, 0.65)))],
    [frame(1, det("laptop"), det("bottle", (0.3, 0.4, 0.4, 0.65)))],  # overlap
    [frame(1, det("laptop"), det("laptop", (0.7, 0.3, 0.9, 0.7)))],
    [frame(1, det("laptop"), det("bottle", (0.52, 0.4, 0.6, 0.65), 0.5))],
    [frame(1, det("laptop"), det("bottle", (0.52, 0.8, 0.6, 0.95)))],
    [frame(1, det("laptop"), det("bottle", (0.52, 0.4, 0.6, 0.65)),
           quality_issues=["image_blurry"])],
])
def test_unsupported_spatial_relationship_is_short_and_uncertain(ask, frames):
    answer = ask(SPATIAL[0], frames)
    assert "can't reliably tell" in answer.answer_text
    assert answer.uncertainty.level == "high"
    assert len(answer.answer_text) < 140
    assert "bottle" not in answer.answer_text and "chair" not in answer.answer_text


@pytest.mark.parametrize("question, expected", [
    *[(q, ("history", "bottle")) for q in HISTORY],
    *[(q, ("spatial", "laptop")) for q in SPATIAL],
    ("What is next to the laptop stand?", ("spatial", "laptop stand")),
    ("Describe this room.", ("scene", None)),
    ("What is in front of me?", ("scene", None)),
    ("What does the sign say?", ("read_text", None)),
    ("What objects did you see earlier?", ("history", None)),
    ("Did you see a bottleneck before?", ("history", None)),
])
def test_exact_question_routing(question, expected):
    assert classify_with_target(question, {"laptop stand"}) == expected


@pytest.mark.parametrize("question", HISTORY)
def test_history_retrieval_names_target_even_without_recent_bottle(question):
    plan = plan_question_retrieval(question, detection_vocabulary=frozenset({"chair"}), now=NOW)
    assert plan.observation_query.labels == ("bottle",)


@pytest.mark.parametrize("question", SPATIAL)
def test_spatial_does_not_retrieve_historical_neighbors(question):
    plan = plan_question_retrieval(question, detection_vocabulary=frozenset({"laptop"}), now=NOW)
    assert not plan.run_visual_memory_query and not plan.run_semantic_similarity


@pytest.mark.parametrize("question", HISTORY)
def test_service_retrieves_past_bottle_beyond_recent_twenty_and_other_session(question):
    sid = uuid4()
    store = MemoryStore()
    memory = InMemoryVisualMemory(max_frames_per_session=100)
    consent = ConsentRecord(policy_version="test", camera=True, recorded_at=NOW)

    def record(age, label, session_id=sid):
        evidence = FrameEvidence(session_id=session_id, frame_id=uuid4(),
            captured_at=NOW - timedelta(seconds=age), detections=[det(label)],
            provenance=EvidenceProvenance(pipeline_version="test", processed_width=640,
                processed_height=480, detection=AnalysisRun(provider="test", status="ok"),
                ocr=AnalysisRun(provider="none", status="unavailable")))
        memory.record(evidence, consent=consent, session_active=True,
                      retention=timedelta(hours=2), now=NOW)
        if session_id == sid:
            store.add_frame(evidence)
        return evidence

    past = record(3600, "bottle")
    record(3600, "cup", session_id=uuid4())
    for seconds in range(25, 0, -1):
        record(seconds, "chair")

    def unexpected_model(*args, **kwargs):
        pytest.fail("Historical question must use evidence templates")

    service = QuestionService(store=store, visual_memory=memory, clock=lambda: NOW,
        vlm=SmolVlmProvider(Path("unused"), clock=lambda: NOW, inferencer=unexpected_model),
        settings=Settings(_env_file=None))
    answer = service.answer_question(QuestionCreate(session_id=sid, language="en", question_text=question))
    assert answer.answer_text.startswith("Yes,") and "bottle" in answer.answer_text
    assert [r.frame_id for r in answer.evidence_refs] == [past.frame_id]
    # A target seen only in another session cannot answer this session's question.
    other = service.answer_question(QuestionCreate(session_id=sid, language="en",
                                                   question_text="Was there a cup earlier?"))
    assert other.answer_text.startswith("No,")
