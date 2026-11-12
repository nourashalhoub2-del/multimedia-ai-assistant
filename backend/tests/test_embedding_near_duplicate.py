"""Task 41: CLIP near-duplicate suppression in frame ingestion."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.schemas.evidence import AnalysisRun, EvidenceProvenance, FrameEvidence
from app.services.storage.memory_store import MemoryStore
from app.services.vision.embeddings.similarity import cosine_distance, is_near_duplicate
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.pipeline import VisionResult


@pytest.mark.parametrize(
    ("a", "b", "near"),
    [
        ([1.0, 0.0], [0.99, 0.01], True),
        ([1.0, 0.0], [0.0, 1.0], False),
    ],
)
def test_cosine_near_duplicate_threshold(a, b, near) -> None:
    assert is_near_duplicate(a, b, max_distance=0.06) is near
    if near:
        assert cosine_distance(a, b) <= 0.06
    else:
        assert cosine_distance(a, b) > 0.5


def _frame(
    session_id, vector: list[float], *, captured_at: datetime | None = None
) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=captured_at or datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc),
        detections=[],
        clip_embedding=vector,
        provenance=EvidenceProvenance(
            pipeline_version="vision-pipeline/0.3",
            processed_width=8,
            processed_height=8,
            detection=AnalysisRun(provider="d", status="ok"),
            ocr=AnalysisRun(provider="none", status="unavailable"),
            embedding=AnalysisRun(provider="fake-clip", status="ok"),
        ),
    )


@pytest.fixture
def ingestion(session_registry, memory_store: MemoryStore, fake_clock) -> FrameIngestionService:
    from app.services.memory.visual_memory import InMemoryVisualMemory
    from app.services.vision.decoder import PillowDecoder
    from app.services.vision.pipeline import VisionPipeline

    class _Rt:
        def pipeline(self):
            return VisionPipeline(decoder=PillowDecoder(), clock=fake_clock)

        def status(self):
            return {}

    return FrameIngestionService(
        registry=session_registry,
        store=memory_store,
        visual_memory=InMemoryVisualMemory(),
        runtime=_Rt(),
        min_interval_ms=0,
        rate_limit_per_minute=10,
        max_concurrent=1,
        retention=timedelta(hours=1),
        clock=fake_clock,
        monotonic=lambda: 1000.0,
        embedding_duplicate_max_distance=0.06,
    )


def test_near_duplicate_match_is_session_scoped(ingestion, memory_store) -> None:
    a, b = uuid4(), uuid4()
    anchor = [1.0] + [0.0] * 511
    near = [0.99, 0.01] + [0.0] * 510
    far = [0.0, 1.0] + [0.0] * 510
    first = _frame(a, anchor)
    memory_store.add_frame(first)
    memory_store.add_frame(_frame(b, anchor))
    assert ingestion._near_duplicate_match(a, VisionResult("complete", _frame(a, near), (), (), {})) is not None
    assert ingestion._near_duplicate_match(b, VisionResult("complete", _frame(b, near), (), (), {})) is not None
    assert ingestion._near_duplicate_match(a, VisionResult("complete", _frame(a, far), (), (), {})) is None


@pytest.mark.parametrize(
    ("matching_position", "is_duplicate"),
    [(3, True), (8, True), (9, False)],
    ids=["within-lookback", "eighth-most-recent", "ninth-most-recent"],
)
def test_near_duplicate_match_respects_lookback(
    ingestion, memory_store, fake_clock, matching_position, is_duplicate
) -> None:
    session_id = uuid4()
    now = fake_clock()
    matching_vector = [1.0] + [0.0] * 511
    different_vector = [0.0, 1.0] + [0.0] * 510
    frames = [
        _frame(
            session_id,
            matching_vector if position == matching_position else different_vector,
            captured_at=now - timedelta(seconds=position),
        )
        for position in range(1, 10)
    ]
    for frame in frames:
        memory_store.add_frame(frame)
    memory_store.add_frame(_frame(uuid4(), matching_vector, captured_at=now - timedelta(milliseconds=1)))

    incoming = _frame(session_id, matching_vector, captured_at=now)
    result = VisionResult("complete", incoming, (), (), {})
    expected = frames[matching_position - 1] if is_duplicate else None
    assert ingestion._near_duplicate_match(session_id, result) == expected
