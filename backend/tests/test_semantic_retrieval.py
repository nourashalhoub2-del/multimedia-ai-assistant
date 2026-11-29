"""Task 40 — semantic (cosine/pgvector) retrieval via VisualMemory → QuestionService.

Uses **synthetic 512-d vectors** only. Not evidence of OpenCLIP or real pgvector hosts
unless ``TEST_DATABASE_URL`` integration tests run separately.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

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
from app.services.memory.visual_memory import InMemoryVisualMemory, PostgresVisualMemory, SEARCH_SIMILAR
from app.services.vision.embeddings.validation import InvalidEmbeddingVector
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


def _frame(session_id, *, embedding: list[float] | None, minutes: int = 0) -> FrameEvidence:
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


def test_search_similar_orders_by_distance_and_skips_missing_embeddings() -> None:
    memory = InMemoryVisualMemory()
    sid = uuid4()
    far = _frame(sid, embedding=_vec(2), minutes=0)
    near = _frame(sid, embedding=_vec(0, peak=0.99), minutes=1)
    no_emb = _frame(sid, embedding=None, minutes=2)
    memory.record(far, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW)
    memory.record(near, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW)
    memory.record(no_emb, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW)
    hits = memory.search_similar(sid, _vec(0), limit=10)
    assert len(hits) == 2
    assert hits[0].distance <= hits[1].distance
    assert {h.frame_id for h in hits} == {near.frame_id, far.frame_id}


def test_search_similar_respects_time_window() -> None:
    memory = InMemoryVisualMemory()
    sid = uuid4()
    old = _frame(sid, embedding=_vec(0, peak=0.98), minutes=0)
    old = old.model_copy(update={"captured_at": NOW - timedelta(hours=2)})
    recent = _frame(sid, embedding=_vec(0, peak=0.99), minutes=0)
    recent = recent.model_copy(update={"captured_at": NOW - timedelta(minutes=2)})
    memory.record(old, consent=CONSENT, session_active=True, retention=timedelta(hours=4), now=NOW)
    memory.record(recent, consent=CONSENT, session_active=True, retention=timedelta(hours=4), now=NOW)
    since = NOW - timedelta(minutes=5)
    hits = memory.search_similar(sid, _vec(0), limit=5, since=since)
    assert len(hits) == 1
    assert hits[0].frame_id == recent.frame_id


def test_search_similar_rejects_malformed_query_vector() -> None:
    memory = InMemoryVisualMemory()
    with pytest.raises(InvalidEmbeddingVector):
        memory.search_similar(uuid4(), [0.0] * 512)


def test_question_semantic_time_window_excludes_old_similar_frame() -> None:
    from app.config import Settings

    memory = InMemoryVisualMemory()
    sid = uuid4()
    anchor = _frame(sid, embedding=_vec(0), minutes=0)
    anchor = anchor.model_copy(update={"captured_at": NOW})
    older_match = _frame(sid, embedding=_vec(0, peak=0.99), minutes=0)
    older_match = older_match.model_copy(update={"captured_at": NOW - timedelta(hours=1)})
    memory.record(anchor, consent=CONSENT, session_active=True, retention=timedelta(hours=2), now=NOW)
    memory.record(older_match, consent=CONSENT, session_active=True, retention=timedelta(hours=2), now=NOW)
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
    svc.answer_question(
        QuestionCreate(
            session_id=sid,
            question_text="In the last 5 minutes, did I see something similar before?",
            language="en",
        )
    )
    assert vlm.last_context is not None
    extra_ids = {
        f.frame_id
        for f in vlm.last_context.evidence_frames
        if f.frame_id != anchor.frame_id
    }
    assert older_match.frame_id not in extra_ids


def test_postgres_search_similar_sql_includes_time_and_session_filters() -> None:
    from tests.test_visual_memory import FakeConnection

    conn = FakeConnection()
    conn.search_rows = []
    memory = PostgresVisualMemory(conn, clock=lambda: NOW, retention=timedelta(minutes=3))
    query = _vec(0)
    sid = uuid4()
    since = NOW - timedelta(minutes=10)
    memory.search_similar(sid, query, limit=3, since=since)
    sql, params = conn.statements[-1]
    assert sql.strip().startswith("SELECT") and SEARCH_SIMILAR.split()[0] == "SELECT"
    assert params[1] == sid
    assert params[2] == NOW
    assert params[3] == NOW - timedelta(minutes=3)
    assert params[4:6] == (since, since)
    assert "session_id" in sql and "captured_at >=" in sql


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
