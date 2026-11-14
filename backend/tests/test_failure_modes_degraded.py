"""Task 65 — failure modes and degraded operation (mocked)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.schemas.evidence import Uncertainty
from app.schemas.questions import QuestionCreate
from app.schemas.vlm import QuestionContext, VlmAnswerDraft
from app.services.questions.question_service import QuestionService
from app.services.questions.vlm_degradation import generate_answer_with_degradation
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.protocol import VlmProvider
from tests.fixtures.evidence import SESSION_A, sample_evidence


class BrokenVlm:
    provider_name = "broken-test"

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        raise RuntimeError("simulated VLM crash")


class OkVlm:
    provider_name = "ok"

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        return VlmAnswerDraft(
            answer_text="from-model",
            language=context.language,
            uncertainty=Uncertainty(level="low", message="test"),
            evidence_refs=[],
        )


class BrokenMemory:
    def query(self, session_id, query):
        raise RuntimeError("db down")

    def search_similar(self, *args, **kwargs):
        raise RuntimeError("db down")

    def fetch_observations(self, *args, **kwargs):
        raise RuntimeError("db down")


NOW = datetime(2026, 11, 13, 14, 0, tzinfo=timezone.utc)


def test_empty_evidence_high_uncertainty_not_fabricated(client: TestClient) -> None:
    r = client.post(
        "/api/v1/questions",
        json={"session_id": str(SESSION_A), "question_text": "What color is the sky?", "language": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["uncertainty"]["level"] == "high"
    assert body["evidence_refs"] == []
    assert "not sure" in body["answer_text"].lower() or "did not" in body["answer_text"].lower()


def test_vlm_crash_degrades_to_high_uncertainty_not_500() -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence())
    svc = QuestionService(
        store=store,
        vlm=BrokenVlm(),
        settings=Settings(_env_file=None, questions_vlm_fail_closed=False),
        clock=lambda: NOW,
    )
    resp = svc.answer_question(
        QuestionCreate(session_id=SESSION_A, question_text="What did the sign say?", language="en")
    )
    assert resp.uncertainty.level == "high"
    assert resp.uncertainty.reason_code == "vlm_unavailable"
    assert resp.answer_text


def test_vlm_fail_closed_raises_service_unavailable() -> None:
    grounded = GroundedTemplateProvider(clock=lambda: NOW)
    ctx = QuestionContext(
        session_id=SESSION_A,
        question_text="What is there?",
        language="en",
        evidence_frames=[],
    )
    with pytest.raises(ServiceUnavailableError) as err:
        generate_answer_with_degradation(
            BrokenVlm(), ctx, grounded=grounded, fail_closed=True
        )
    assert err.value.error == "vlm_unavailable"


def test_vlm_ok_not_degraded() -> None:
    grounded = GroundedTemplateProvider(clock=lambda: NOW)
    ctx = QuestionContext(session_id=SESSION_A, question_text="Hi", language="en")
    draft = generate_answer_with_degradation(OkVlm(), ctx, grounded=grounded, fail_closed=False)
    assert draft.answer_text == "from-model"


def test_memory_retrieval_failure_still_answers_without_extra_frames() -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence())
    svc = QuestionService(
        store=store,
        vlm=OkVlm(),
        settings=Settings(_env_file=None, vlm_provider="grounded", questions_vlm_fail_closed=False),
        visual_memory=BrokenMemory(),  # type: ignore[arg-type]
        clock=lambda: NOW,
    )
    resp = svc.answer_question(
        QuestionCreate(
            session_id=SESSION_A,
            question_text="What did you see in the last 5 minutes?",
            language="en",
        )
    )
    assert resp.answer_text == "from-model"


def test_no_evidence_differs_from_vlm_unavailable() -> None:
    store = MemoryStore()
    svc = QuestionService(
        store=store,
        vlm=BrokenVlm(),
        settings=Settings(_env_file=None, questions_vlm_fail_closed=False),
        clock=lambda: NOW,
    )
    empty = svc.answer_question(
        QuestionCreate(session_id=SESSION_A, question_text="What is there?", language="en")
    )
    assert empty.uncertainty.reason_code != "vlm_unavailable"
    store.add_frame(sample_evidence())
    broken = svc.answer_question(
        QuestionCreate(session_id=SESSION_A, question_text="What did the sign say?", language="en")
    )
    assert broken.uncertainty.reason_code == "vlm_unavailable"
