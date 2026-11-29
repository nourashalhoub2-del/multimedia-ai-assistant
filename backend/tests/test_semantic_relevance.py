"""Hybrid relevance regressions: synthetic vectors, not model accuracy claims."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection, OcrLine
from app.schemas.sessions import ConsentRecord
from app.services.memory.semantic_search import BACKGROUND_PROMPTS, search
from app.services.memory.visual_memory import InMemoryVisualMemory

NOW = datetime.now(timezone.utc)
BOX = BoundingBox(x_min=0, y_min=0, x_max=1, y_max=1)


class Embedder:
    name, model_version = "test", "test/1"

    def embed_text(self, text):
        return [0., 1., 0.] if text in BACKGROUND_PROMPTS else [1., 0., 0.]


def frame(sid, *, labels=(), ocr=(), vector=None, issues=(), captured_at=NOW):
    return FrameEvidence(frame_id=uuid4(), session_id=sid, captured_at=captured_at,
        detections=[ObjectDetection(label=l, confidence=.9, bbox=BOX) for l in labels],
        ocr_lines=[OcrLine(text=t, confidence=.9, bbox=BOX) for t in ocr], clip_embedding=vector,
        provenance=EvidenceProvenance(pipeline_version="test", processed_width=64, processed_height=64,
            detection=AnalysisRun(provider="test", status="ok"), ocr=AnalysisRun(provider="test", status="ok"),
            embedding=AnalysisRun(provider="test", model_version="test/1", status="ok"), quality_issues=list(issues)))


def record(memory, *frames):
    for f in frames:
        memory.record(f, consent=ConsentRecord(camera=True, policy_version="test", recorded_at=NOW),
                      session_active=True, retention=timedelta(minutes=3), now=NOW)


def run(memory, sid, query="cup", limit=12):
    return search(memory, Embedder(), sid, query, now=NOW, retention=timedelta(minutes=3), limit=limit)


def test_hybrid_promotes_cup_above_laptop_and_does_not_fill_k():
    m, sid = InMemoryVisualMemory(), uuid4()
    laptop = frame(sid, labels=["laptop", "keyboard"], vector=[.9, .95, 0])
    cup = frame(sid, labels=["laptop", "cup"], vector=[.8, .7, 0])
    record(m, laptop, cup)
    hits = run(m, sid, "Something used for drinking")
    assert [h.evidence.frame_id for h in hits] == [cup.frame_id]
    assert hits[0].similarity == pytest.approx(.8 / (.8**2+.7**2)**.5)


@pytest.mark.parametrize("issues", [["image_too_dark"], ["image_blurry"], ["image_overexposed"]])
def test_quality_filters_even_corroborated_frames(issues):
    m, sid = InMemoryVisualMemory(), uuid4()
    record(m, frame(sid, labels=["cup"], vector=[1, 0, 0], issues=issues))
    assert run(m, sid) == []


def test_missing_and_incomplete_labels_keep_visual_semantics():
    m, sid = InMemoryVisualMemory(), uuid4()
    wanted = [frame(sid, labels=labels, vector=[1, .1, 0]) for labels in ([], ["laptop"])]
    record(m, *wanted, frame(sid, vector=[.1, 1, 0]))
    assert {h.evidence.frame_id for h in run(m, sid)} == {f.frame_id for f in wanted}


def test_ocr_without_embedding_and_token_boundaries():
    m, sid = InMemoryVisualMemory(), uuid4()
    wanted = frame(sid, ocr=["BOOK CLUB"])
    record(m, wanted, frame(sid, ocr=["BOOKKEEPER"]), frame(sid, ocr=["the"]))
    assert [h.evidence.frame_id for h in run(m, sid, "book")] == [wanted.frame_id]


def test_room_number_requires_literal_ocr_even_with_strong_visual_similarity():
    m, sid = InMemoryVisualMemory(), uuid4()
    wanted = frame(sid, ocr=["ROOM 204"])
    record(m, wanted, frame(sid, labels=["room"], vector=[1, 0, 0]))
    assert [h.evidence.frame_id for h in run(m, sid, "ROOM 204")] == [wanted.frame_id]


def test_expiry_foreign_session_and_unrelated_query():
    m, sid = InMemoryVisualMemory(), uuid4()
    record(m, frame(uuid4(), labels=["cup"], vector=[1, 0, 0]),
           frame(sid, labels=["cup"], vector=[1, 0, 0], captured_at=NOW-timedelta(minutes=3)),
           frame(sid, labels=["laptop"], vector=[.1, 1, 0]))
    assert run(m, sid) == []


def test_embedding_checkpoint_mismatch_cannot_supply_semantic_evidence():
    m, sid = InMemoryVisualMemory(), uuid4()
    f = frame(sid, vector=[1, 0, 0])
    f.provenance.embedding.model_version = "other"
    record(m, f)
    assert run(m, sid) == []


def test_long_valid_semantic_query_does_not_become_an_invalid_label_filter():
    m, sid = InMemoryVisualMemory(), uuid4()
    assert run(m, sid, "x" * 200) == []


def test_lexical_candidates_outside_vector_pool_and_limit():
    m, sid = InMemoryVisualMemory(max_frames_per_session=200), uuid4()
    wanted = frame(sid, labels=["cup"], vector=[.1, 1, 0])
    record(m, wanted, *[frame(sid, vector=[.8, 1, 0]) for _ in range(110)])
    assert [h.evidence.frame_id for h in run(m, sid, limit=1)] == [wanted.frame_id]


def test_consent_is_checked_again_after_encoding():
    from app.services.vision.ingestion import FrameIngestionService
    from app.core.exceptions import ForbiddenError
    m, sid = InMemoryVisualMemory(), uuid4()
    session = SimpleNamespace(status="active", consent=SimpleNamespace(camera=True))
    class RevokingEmbedder(Embedder):
        def embed_text(self, text):
            session.consent.camera = False
            return super().embed_text(text)
    svc = FrameIngestionService(registry=SimpleNamespace(get_session=lambda _:session), store=None,
        visual_memory=m, runtime=SimpleNamespace(pipeline=lambda:SimpleNamespace(embedder=RevokingEmbedder())),
        min_interval_ms=1, rate_limit_per_minute=60, max_concurrent=1,
        retention=timedelta(minutes=3), clock=lambda:NOW)
    with pytest.raises(ForbiddenError):
        svc.search_by_meaning(sid, "cup")
