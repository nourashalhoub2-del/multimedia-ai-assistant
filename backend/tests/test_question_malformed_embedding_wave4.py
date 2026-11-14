"""Task 40/65 — semantic path tolerates malformed anchor embeddings (session-scoped)."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.protocol import VlmProvider
from app.schemas.vlm import QuestionContext, VlmAnswerDraft
from tests.fixtures.evidence import sample_evidence

NOW = datetime(2026, 11, 13, 20, 0, tzinfo=timezone.utc)


class _OkVlm(VlmProvider):
    provider_name = "ok"

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        return VlmAnswerDraft(
            answer_text="ok",
            language=context.language,
            uncertainty=__import__("app.schemas.evidence", fromlist=["Uncertainty"]).Uncertainty(
                level="low", message="test"
            ),
            evidence_refs=[],
        )


class _Memory:
    def search_similar(self, *args, **kwargs):
        raise AssertionError("must not search with invalid anchor")

    def query(self, *args, **kwargs):
        return type("Page", (), {"observations": []})()

    def fetch_observations(self, *args, **kwargs):
        return []


def test_malformed_clip_embedding_skips_semantic_without_crash() -> None:
    sid = uuid4()
    bad = sample_evidence(session_id=sid)
    bad = bad.model_copy(update={"clip_embedding": [0.0] * 10})
    store = MemoryStore()
    store.add_frame(bad)
    svc = QuestionService(
        store=store,
        vlm=_OkVlm(),
        settings=Settings(_env_file=None, vlm_provider="grounded"),
        visual_memory=_Memory(),  # type: ignore[arg-type]
        clock=lambda: NOW,
    )
    resp = svc.answer_question(
        QuestionCreate(
            session_id=sid,
            question_text="Did I see something similar before?",
            language="en",
        )
    )
    assert resp.answer_text == "ok"
