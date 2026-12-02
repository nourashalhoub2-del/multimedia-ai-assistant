"""Task 40: semantic retrieval must appear in grounded evidence_refs (session-scoped)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.config import Settings
from app.schemas.evidence import (
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
)
from app.schemas.questions import QuestionCreate
from app.schemas.sessions import ConsentRecord
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.grounded_provider import GroundedTemplateProvider

NOW = datetime(2026, 11, 11, 14, 0, tzinfo=timezone.utc)
BOX = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.4, y_max=0.4)
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)


def _vec(axis: int, peak: float = 1.0) -> list[float]:
    v = [0.0] * 512
    v[axis] = peak
    return v


def _evidence(session_id, *, embedding: list[float], minutes_ago: int = 0) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=NOW - timedelta(minutes=minutes_ago),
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


def test_grounded_similar_cites_semantic_frames_with_relevance() -> None:
    sid = uuid4()
    anchor = _evidence(sid, embedding=_vec(0), minutes_ago=0)
    older_similar = _evidence(sid, embedding=_vec(0, peak=0.99), minutes_ago=5)
    provider = GroundedTemplateProvider(clock=lambda: NOW)
    ctx = QuestionContext(
        session_id=sid,
        question_text="Did I see something similar before?",
        language="en",
        evidence_frames=[
            EvidenceFrame.from_frame_evidence(anchor),
            EvidenceFrame.from_frame_evidence(older_similar, relevance_score=0.92),
        ],
        retrieved_frame_ids=[older_similar.frame_id],
    )
    draft = provider.generate_answer(ctx)
    cited = {ref.frame_id for ref in draft.evidence_refs}
    assert older_similar.frame_id in cited
    assert any(ref.relevance_score is not None and ref.relevance_score >= 0.5 for ref in draft.evidence_refs)
    assert "similar" in draft.answer_text.lower()


def test_grounded_similar_ignores_low_relevance_retrieval() -> None:
    sid = uuid4()
    anchor = _evidence(sid, embedding=_vec(0))
    irrelevant = _evidence(sid, embedding=_vec(3), minutes_ago=3)
    provider = GroundedTemplateProvider(clock=lambda: NOW)
    ctx = QuestionContext(
        session_id=sid,
        question_text="Did an earlier view look similar to this one?",
        language="en",
        evidence_frames=[
            EvidenceFrame.from_frame_evidence(anchor),
            EvidenceFrame.from_frame_evidence(irrelevant, relevance_score=0.05),
        ],
        retrieved_frame_ids=[irrelevant.frame_id],
    )
    draft = provider.generate_answer(ctx)
    assert irrelevant.frame_id not in {ref.frame_id for ref in draft.evidence_refs}


def test_question_api_never_cites_other_session_frames() -> None:
    from datetime import timedelta

    memory = InMemoryVisualMemory()
    a, b = uuid4(), uuid4()
    anchor = _evidence(a, embedding=_vec(0))
    secret = _evidence(b, embedding=_vec(0))
    memory.record(anchor, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW)
    memory.record(secret, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW)
    store = MemoryStore()
    store.add_frame(anchor)
    svc = QuestionService(
        store=store,
        vlm=GroundedTemplateProvider(clock=lambda: NOW),
        settings=Settings(_env_file=None, vlm_provider="grounded"),
        visual_memory=memory,
        clock=lambda: NOW,
    )
    response = svc.answer_question(
        QuestionCreate(session_id=a, question_text="Did I see something similar earlier?", language="en")
    )
    cited = {ref.frame_id for ref in response.evidence_refs}
    assert secret.frame_id not in cited
    assert all(ref.frame_id in {anchor.frame_id} | cited for ref in response.evidence_refs)


def test_similar_without_embeddings_has_no_fabricated_refs() -> None:
    sid = uuid4()
    plain = _evidence(sid, embedding=None).model_copy(update={"clip_embedding": None})
    provider = GroundedTemplateProvider(clock=lambda: NOW)
    ctx = QuestionContext(
        session_id=sid,
        question_text="Did I see something similar?",
        language="en",
        evidence_frames=[EvidenceFrame.from_frame_evidence(plain)],
        retrieved_frame_ids=[],
    )
    draft = provider.generate_answer(ctx)
    assert draft.uncertainty.reason_code == "no_similar_history"
    assert {ref.frame_id for ref in draft.evidence_refs} == {plain.frame_id}
    assert all(ref.relevance_score is None for ref in draft.evidence_refs)


@pytest.mark.parametrize(
    ("question", "language", "duration"),
    [
        ("Did I see something similar in the last five minutes?", "en", timedelta(minutes=5)),
        ("What did you see in the past 30 seconds?", "en", timedelta(seconds=30)),
        ("What changed in the last two hours?", "en", timedelta(hours=2)),
        ("هل رأيت شيئًا مشابهًا في آخر ٥ دقائق؟", "ar", timedelta(minutes=5)),
        ("Did I see something similar before?", "en", None),
        ("Did I see something similar in the last week?", "en", None),
    ],
    ids=["similar", "history", "change", "arabic", "no-duration", "unsupported-duration"],
)
def test_semantic_search_passes_recognized_time_bounds(monkeypatch, question, language, duration) -> None:
    sid = uuid4()
    anchor = _evidence(sid, embedding=_vec(0), minutes_ago=180)
    memory = InMemoryVisualMemory()
    search = Mock(return_value=[])
    monkeypatch.setattr(memory, "search_similar", search)
    clock = Mock(return_value=NOW)
    service = QuestionService(
        store=MemoryStore(),
        vlm=GroundedTemplateProvider(clock=lambda: NOW),
        settings=Settings(_env_file=None, vlm_provider="grounded"),
        visual_memory=memory,
        clock=clock,
    )

    body = QuestionCreate(session_id=sid, question_text=question, language=language)
    service._retrieve_semantic(body, [anchor])

    if duration is None:
        search.assert_called_once_with(sid, anchor.clip_embedding, limit=5)
        clock.assert_not_called()
    else:
        search.assert_called_once_with(sid, anchor.clip_embedding, limit=5, since=NOW - duration, until=NOW)
        clock.assert_called_once_with()


def test_bounded_similar_question_cites_only_eligible_semantic_match(monkeypatch) -> None:
    sid = uuid4()
    anchor = _evidence(sid, embedding=_vec(0), minutes_ago=6)
    current = _evidence(sid, embedding=_vec(1)).model_copy(update={"clip_embedding": None})
    closer_outside = _evidence(sid, embedding=_vec(0), minutes_ago=7)
    eligible = _evidence(sid, embedding=[0.8, 0.6] + [0.0] * 510, minutes_ago=5)

    store = MemoryStore()
    store.add_frame(anchor)
    store.add_frame(current)
    memory = InMemoryVisualMemory()
    for frame in (anchor, closer_outside, eligible):
        memory.record(frame, consent=CONSENT, session_active=True, retention=timedelta(hours=1), now=NOW)

    provider = GroundedTemplateProvider(clock=lambda: NOW)
    generate = Mock(wraps=provider.generate_answer)
    monkeypatch.setattr(provider, "generate_answer", generate)
    service = QuestionService(
        store=store,
        vlm=provider,
        settings=Settings(_env_file=None, vlm_provider="grounded"),
        visual_memory=memory,
        clock=lambda: NOW,
    )
    response = service.answer_question(QuestionCreate(
        session_id=sid, question_text="Did I see something similar in the last five minutes?", language="en",
    ))

    context = generate.call_args.args[0]
    assert context.retrieved_frame_ids == [eligible.frame_id]
    frames = {frame.frame_id: frame for frame in context.evidence_frames}
    assert set(frames) == {current.frame_id, anchor.frame_id, eligible.frame_id}
    assert frames[anchor.frame_id].relevance_score is None

    assert response.uncertainty.reason_code == "semantic_similarity"
    citations = {ref.frame_id: ref for ref in response.evidence_refs}
    assert set(citations) == {current.frame_id, eligible.frame_id}
    assert citations[current.frame_id].relevance_score is None
    assert citations[eligible.frame_id].relevance_score == pytest.approx(0.9)
