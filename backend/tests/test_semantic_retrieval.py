"""Semantic (pgvector) retrieval wired into QuestionService — session isolation."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from app.schemas.evidence import (
    Uncertainty,
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
)
from app.schemas.questions import QuestionCreate
from app.schemas.sessions import ConsentRecord
from app.schemas.vlm import VlmAnswerDraft
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.mock_provider import MockVlmProvider

NOW = datetime(2026, 11, 11, 13, 0, tzinfo=timezone.utc)
BOX = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.4, y_max=0.4)
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)


def _vec(axis: int, peak: float = 1.0) -> list[float]:
    v = [0.0] * 512
    v[axis] = peak
    return v


def _frame(session_id, *, embedding: list[float], minutes: int = 0) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=NOW,
        detections=[ObjectDetection(label="chair", confidence=0.9, bbox=BOX)],
        clip_embedding=embedding,
        provenance=EvidenceProvenance(
            pipeline_version="vision-pipeline/0.3",
            processed_width=64,
            processed_height=64,
            detection=AnalysisRun(provider="fake", model_version="v1", status="ok"),
            ocr=AnalysisRun(provider="none", status="unavailable"),
            embedding=AnalysisRun(provider="openclip", model_version="test", status="ok"),
        ),
    )


class _CapturingVlm(MockVlmProvider):
    last_context = None

    def generate_answer(self, context):
        self.last_context = context
        return VlmAnswerDraft(
            answer_text="ok",
            language=context.language,
            uncertainty=Uncertainty(level="low", message="test"),
            evidence_refs=[],
        )


def test_semantic_retrieval_uses_anchor_and_scores_relevance() -> None:
    from app.config import Settings

    memory = InMemoryVisualMemory()
    sid = uuid4()
    anchor = _frame(sid, embedding=_vec(0))
    similar = _frame(sid, embedding=_vec(0, peak=0.99))
    from datetime import timedelta

    memory.record(
        anchor, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW
    )
    memory.record(
        similar, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW
    )
    store = MemoryStore()
    store.add_frame(anchor)
    vlm = _CapturingVlm()
    svc = QuestionService(
        store=store,
        vlm=vlm,
        settings=Settings(_env_file=None),
        visual_memory=memory,
        clock=lambda: NOW,
    )
    body = QuestionCreate(session_id=sid, question_text="Did I see something similar before?", language="en")
    svc.answer_question(body)
    assert vlm.last_context is not None
    extra = [f for f in vlm.last_context.evidence_frames if f.frame_id != anchor.frame_id]
    assert extra
    assert extra[0].relevance_score is not None
    assert extra[0].relevance_score > 0.5


def test_semantic_retrieval_never_leaks_other_sessions() -> None:
    from app.config import Settings
    from datetime import timedelta

    memory = InMemoryVisualMemory()
    a, b = uuid4(), uuid4()
    anchor_a = _frame(a, embedding=_vec(0))
    secret_b = _frame(b, embedding=_vec(0))
    memory.record(
        anchor_a, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW
    )
    memory.record(
        secret_b, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW
    )
    store = MemoryStore()
    store.add_frame(anchor_a)
    vlm = _CapturingVlm()
    svc = QuestionService(
        store=store,
        vlm=vlm,
        settings=Settings(_env_file=None),
        visual_memory=memory,
        clock=lambda: NOW,
    )
    svc.answer_question(
        QuestionCreate(
            session_id=a,
            question_text="Have I seen something like that earlier?",
            language="en",
        )
    )
    assert vlm.last_context is not None
    fetched = {f.frame_id for f in vlm.last_context.evidence_frames}
    assert secret_b.frame_id not in fetched
