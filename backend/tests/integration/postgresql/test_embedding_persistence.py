"""PostgreSQL clip_embedding persistence and cosine retrieval."""

from __future__ import annotations

import json
import math
from contextlib import closing
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.db.psycopg_adapter import connect_sql
from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection
from app.schemas.sessions import ConsentInput, ConsentRecord
from app.services.memory.visual_memory import PostgresVisualMemory
from app.services.sessions.postgres_registry import PostgresSessionRegistry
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


@pytest.mark.postgresql
def test_real_openclip_checkpoint_produces_stored_vector(request: pytest.FixtureRequest) -> None:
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

    # Use a pre-migrated test database. The pg_conn fixture commits a truncate.
    database_url = request.getfixturevalue("pg_available")
    provider = OpenClipEmbeddingProvider(str(resolved), device="cpu")
    rgb = bytes([128, 64, 32] * (32 * 32))
    vector = provider.embed_rgb(rgb, 32, 32)
    assert len(vector) == 512
    assert all(isinstance(value, (int, float)) and math.isfinite(value) for value in vector)
    assert math.hypot(*vector) == pytest.approx(1.0, abs=1e-5)

    consent = ConsentInput(policy_version="t", camera=True)
    pg_sql, pg_conn = connect_sql(database_url)
    with closing(pg_conn), pg_conn.transaction(force_rollback=True):
        registry = PostgresSessionRegistry(
            pg_sql,
            pg_conn,
            session_ttl_seconds=3600,
            viewer_grant_ttl_seconds=600,
            max_viewer_grants=2,
            metadata_retention_seconds=3600,
            clock=lambda: NOW,
        )
        memory = PostgresVisualMemory(pg_sql)
        session, _ = registry.create_session(consent)
        other_session, _ = registry.create_session(consent)
        evidence = FrameEvidence(
            frame_id=uuid4(),
            session_id=session.session_id,
            captured_at=NOW,
            clip_embedding=vector,
            provenance=EvidenceProvenance(
                pipeline_version="vision-pipeline/0.3",
                processed_width=32,
                processed_height=32,
                detection=AnalysisRun(provider="none", status="unavailable"),
                ocr=AnalysisRun(provider="none", status="unavailable"),
                embedding=AnalysisRun(
                    provider=provider.name, model_version=provider.model_version, status="ok"
                ),
            ),
        )
        assert memory.record(
            evidence, consent=session.consent, session_active=session.status == "active",
            retention=RETENTION, now=NOW,
        )

        hit, = memory.search_similar(session.session_id, vector)
        assert hit.frame_id == evidence.frame_id
        assert hit.captured_at == evidence.captured_at
        assert hit.distance == pytest.approx(0.0, abs=1e-6)
        assert hit.embedding_provider == provider.name
        assert hit.embedding_model_version == provider.model_version
        observation, = memory.fetch_observations(session.session_id, [hit.frame_id])
        assert observation.frame_id == evidence.frame_id
        assert observation.session_id == session.session_id

        # The store's read methods expose references and distances, so read the
        # column separately to compare every stored component at float32 precision.
        (stored_vector,), = pg_sql.execute(
            "SELECT clip_embedding::text FROM visual_observations "
            "WHERE session_id = %s AND observation_id = %s",
            (session.session_id, hit.frame_id),
        )
        assert json.loads(stored_vector) == pytest.approx(vector, rel=1e-6, abs=1e-8)
        assert memory.search_similar(other_session.session_id, vector) == []
        assert memory.fetch_observations(other_session.session_id, [hit.frame_id]) == []
