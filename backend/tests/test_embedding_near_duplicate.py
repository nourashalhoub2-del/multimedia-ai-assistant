"""Task 41: CLIP near-duplicate suppression in frame ingestion."""

from __future__ import annotations

from datetime import datetime, timezone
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


def _frame(session_id, vector: list[float]) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc),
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


def test_near_duplicate_match_is_session_scoped(session_registry, memory_store, fake_clock) -> None:
    from datetime import timedelta

    from app.services.memory.visual_memory import InMemoryVisualMemory
    from app.services.vision.decoder import PillowDecoder
    from app.services.vision.pipeline import VisionPipeline

    class _Rt:
        def pipeline(self):
            return VisionPipeline(decoder=PillowDecoder(), clock=fake_clock)

        def status(self):
            return {}

    svc = FrameIngestionService(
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
    a, b = uuid4(), uuid4()
    anchor = [1.0] + [0.0] * 511
    near = [0.99, 0.01] + [0.0] * 510
    far = [0.0, 1.0] + [0.0] * 510
    first = _frame(a, anchor)
    memory_store.add_frame(first)
    memory_store.add_frame(_frame(b, anchor))
    assert svc._near_duplicate_match(a, VisionResult("complete", _frame(a, near), (), (), {})) is not None
    assert svc._near_duplicate_match(b, VisionResult("complete", _frame(b, near), (), (), {})) is not None
    assert svc._near_duplicate_match(a, VisionResult("complete", _frame(a, far), (), (), {})) is None
