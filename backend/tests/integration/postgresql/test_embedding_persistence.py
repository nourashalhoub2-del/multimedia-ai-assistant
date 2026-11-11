"""PostgreSQL clip_embedding persistence and cosine retrieval."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection
from app.schemas.sessions import ConsentRecord
from app.services.memory.visual_memory import PostgresVisualMemory
from app.services.vision.embeddings.validation import validate_embedding_vector
from tests.integration.postgresql.conftest import insert_assistant_session

NOW = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)

BOX = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.4, y_max=0.4)
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)
RETENTION = timedelta(hours=1)


def _evidence(session_id, vector: list[float]) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=NOW,
        detections=[ObjectDetection(label="chair", confidence=0.9, bbox=BOX)],
        clip_embedding=vector,
        provenance=EvidenceProvenance(
            pipeline_version="vision-pipeline/0.3",
            processed_width=64,
            processed_height=64,
            detection=AnalysisRun(provider="fake", model_version="v1", status="ok"),
            ocr=AnalysisRun(provider="none", status="unavailable"),
            embedding=AnalysisRun(provider="openclip", model_version="test", status="ok"),
        ),
    )


def test_clip_embedding_persisted_and_similarity_is_session_scoped(pg_conn, pg_sql) -> None:
    sid_a, sid_b = uuid4(), uuid4()
    insert_assistant_session(pg_conn, sid_a)
    insert_assistant_session(pg_conn, sid_b)
    pg_conn.commit()
    memory = PostgresVisualMemory(pg_sql)
    anchor = validate_embedding_vector([1.0] + [0.0] * 511, dimensions=512)
    near = validate_embedding_vector([0.99] + [0.01] + [0.0] * 510, dimensions=512)
    ev_anchor = _evidence(sid_a, anchor)
    ev_near = _evidence(sid_a, near)
    ev_other_session = _evidence(sid_b, anchor)
    assert memory.record(ev_anchor, consent=CONSENT, session_active=True, retention=RETENTION, now=NOW)
    assert memory.record(ev_near, consent=CONSENT, session_active=True, retention=RETENTION, now=NOW)
    assert memory.record(ev_other_session, consent=CONSENT, session_active=True, retention=RETENTION, now=NOW)

    hits_a = memory.search_similar(sid_a, anchor, limit=5)
    assert len(hits_a) >= 2
    assert hits_a[0].frame_id == ev_anchor.frame_id
    assert hits_a[0].distance < hits_a[-1].distance

    hits_b = memory.search_similar(sid_b, anchor, limit=5)
    assert len(hits_b) == 1
    assert hits_b[0].frame_id == ev_other_session.frame_id


def test_real_openclip_checkpoint_produces_stored_vector() -> None:
    import os
    from pathlib import Path

    path = os.environ.get("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT", "").strip()
    if not path:
        pytest.skip("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT not set")
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file() and not (resolved / "open_clip_pytorch_model.bin").is_file():
        pytest.skip("checkpoint path missing")
    pytest.importorskip("torch")
    pytest.importorskip("open_clip")

    from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider

    provider = OpenClipEmbeddingProvider(str(resolved), device="cpu")
    rgb = bytes([128, 64, 32] * (32 * 32))
    vector = provider.embed_rgb(rgb, 32, 32)
    assert len(vector) == 512
