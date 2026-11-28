"""PostgreSQL SessionStore persistence and restart survival."""

from __future__ import annotations

from uuid import uuid4

import pytest

from app.db.psycopg_adapter import PsycopgSqlConnection
from app.services.storage.postgres_session_store import PostgresSessionStore
from app.services.vision.frame_persistence import persist_frame_metadata
from app.services.memory.visual_memory import InMemoryVisualMemory
from tests.integration.postgresql.conftest import insert_assistant_session
from tests.fixtures.evidence import sample_evidence, SESSION_A, T0

pytestmark = pytest.mark.postgresql


def test_persist_frame_metadata_writes_postgres_session_store(pg_conn, pg_sql) -> None:
    from app.schemas.sessions import ConsentRecord
    from datetime import datetime, timedelta, timezone

    insert_assistant_session(pg_conn, SESSION_A)
    pg_conn.commit()
    store = PostgresSessionStore(pg_sql, max_frames_per_session=50)
    memory = InMemoryVisualMemory()
    from app.schemas.evidence import AnalysisRun, EvidenceProvenance

    ev = sample_evidence(session_id=SESSION_A, captured_at=T0)
    ev.provenance = EvidenceProvenance(
        pipeline_version="vision-pipeline/0.3",
        processed_width=64,
        processed_height=48,
        detection=AnalysisRun(provider="fake", model_version="v1", status="ok"),
        ocr=AnalysisRun(provider="fake", model_version="v1", status="ok"),
    )
    now = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
    ev.captured_at = now
    consent = ConsentRecord(policy_version="t", camera=True, recorded_at=now)
    persist_frame_metadata(
        store=store,
        memory=memory,
        evidence=ev,
        expected_session_id=SESSION_A,
        consent=consent,
        session_active=True,
        retention=timedelta(hours=1),
        now=now,
    )
    pg_conn.commit()
    recent = store.list_recent_frame_evidence(SESSION_A, limit=5)
    assert len(recent) == 1 and recent[0].frame_id == ev.frame_id
    assert recent[0].storage_ref is None
    listed = store.list_frames(SESSION_A)
    assert listed.frames[0].frame_id == ev.frame_id


def test_session_store_survives_new_connection(pg_migrated: str) -> None:
    import psycopg
    from datetime import datetime, timezone

    sid = uuid4()
    conn = psycopg.connect(pg_migrated, autocommit=False)
    try:
        insert_assistant_session(conn, sid)
        store = PostgresSessionStore(PsycopgSqlConnection(conn), max_frames_per_session=10)
        ev = sample_evidence(frame_id=uuid4(), session_id=sid, captured_at=datetime.now(timezone.utc), ocr_text="STORED")
        store.add_frame(ev)
        conn.commit()
    finally:
        conn.close()
    conn2 = psycopg.connect(pg_migrated, autocommit=False)
    try:
        store2 = PostgresSessionStore(PsycopgSqlConnection(conn2), max_frames_per_session=10)
        frames = store2.list_frames(sid)
        assert len(frames.frames) == 1
        assert frames.frames[0].ocr_preview == ["STORED"]
    finally:
        conn2.close()
