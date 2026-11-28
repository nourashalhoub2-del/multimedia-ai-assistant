"""Task 66 — PostgreSQL derived-evidence deletion (opt-in via TEST_DATABASE_URL only).

Requires migrated harness with session_store_frames + visual_observations (+ optional pgvector).
Does not create Docker volumes or modify migration history.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.db.psycopg_adapter import PsycopgSqlConnection
from app.schemas.evidence import AnalysisRun, EvidenceProvenance
from app.schemas.sessions import ConsentRecord
from app.services.memory.visual_memory import PostgresVisualMemory
from app.services.storage.postgres_session_store import PostgresSessionStore
from app.services.storage.evidence_purge import purge_derived_evidence
from app.services.vision.frame_persistence import persist_frame_metadata
from tests.fixtures.evidence import sample_evidence, T0
from tests.integration.postgresql.conftest import insert_assistant_session

pytestmark = pytest.mark.postgresql


def test_expiry_retains_metadata_until_deadline_then_cascades(pg_conn, pg_sql, fake_clock) -> None:
    from app.schemas.sessions import ConsentInput
    from app.services.sessions.postgres_registry import PostgresSessionRegistry

    registry = PostgresSessionRegistry(
        pg_sql, pg_conn, session_ttl_seconds=60, viewer_grant_ttl_seconds=30,
        max_viewer_grants=2, metadata_retention_seconds=120, clock=fake_clock,
    )
    store = PostgresSessionStore(pg_sql)
    memory = PostgresVisualMemory(pg_sql)

    def create():
        session, _ = registry.create_session(ConsentInput(policy_version="phase7b-test", camera=True))
        ev = sample_evidence(frame_id=uuid4(), session_id=session.session_id, captured_at=fake_clock.now)
        ev.provenance = EvidenceProvenance(
            pipeline_version="vision-pipeline/test", processed_width=64, processed_height=48,
            detection=AnalysisRun(provider="fake", status="ok"),
            ocr=AnalysisRun(provider="fake", status="ok"),
        )
        store.add_frame(ev)
        assert memory.record(ev, consent=session.consent, session_active=True,
                             retention=timedelta(hours=1), now=fake_clock.now)
        pg_conn.commit()
        return session.session_id

    a = create()
    fake_clock.advance(30)
    b = create()
    fake_clock.advance(31)
    first = registry.purge_expired(retention_seconds=120)
    assert first.newly_expired == 1 and first.purged_sessions == 0
    assert _count_rows(pg_conn, "assistant_sessions", a) == 1
    assert _count_rows(pg_conn, "visual_observations", a) == 1
    pg_conn.commit()

    fake_clock.advance(120)
    second = registry.purge_expired(retention_seconds=120)
    assert second.purged_session_ids == (a,)
    for table in ("assistant_sessions", "session_credentials", "session_store_frames", "visual_observations"):
        assert _count_rows(pg_conn, table, a) == 0
        assert _count_rows(pg_conn, table, b) == 1


def _count_rows(conn, table: str, session_id: UUID) -> int:
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM {table} WHERE session_id = %s", (str(session_id),))
        return int(cur.fetchone()[0])


def test_delete_frames_removes_session_store_rows_only(pg_conn, pg_sql) -> None:
    sid = uuid4()
    insert_assistant_session(pg_conn, sid)
    pg_conn.commit()
    store = PostgresSessionStore(pg_sql, max_frames_per_session=20)
    ev = sample_evidence(session_id=sid, captured_at=T0)
    store.add_frame(ev)
    pg_conn.commit()
    assert _count_rows(pg_conn, "session_store_frames", sid) == 1
    removed = store.delete_frames(sid)
    pg_conn.commit()
    assert removed == 1
    assert _count_rows(pg_conn, "session_store_frames", sid) == 0
    assert store.list_recent_frame_evidence(sid) == []


def test_purge_derived_evidence_clears_store_and_visual_memory(pg_conn, pg_sql) -> None:
    sid = uuid4()
    insert_assistant_session(pg_conn, sid)
    pg_conn.commit()
    store = PostgresSessionStore(pg_sql, max_frames_per_session=20)
    memory = PostgresVisualMemory(pg_sql)
    now = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
    consent = ConsentRecord(policy_version="t", camera=True, recorded_at=now)
    ev = sample_evidence(session_id=sid, captured_at=now)
    ev.provenance = EvidenceProvenance(
        pipeline_version="vision-pipeline/0.3",
        processed_width=64,
        processed_height=48,
        detection=AnalysisRun(provider="fake", model_version="v1", status="ok"),
        ocr=AnalysisRun(provider="fake", model_version="v1", status="ok"),
    )
    persist_frame_metadata(
        store=store,
        memory=memory,
        evidence=ev,
        expected_session_id=sid,
        consent=consent,
        session_active=True,
        retention=timedelta(hours=1),
        now=now,
    )
    pg_conn.commit()
    assert _count_rows(pg_conn, "session_store_frames", sid) == 1
    assert _count_rows(pg_conn, "visual_observations", sid) == 1

    result = purge_derived_evidence(sid, store, memory, ingestion=None)
    pg_conn.commit()
    assert result.complete
    assert result.frames_removed >= 1
    assert result.visual_memory_removed >= 1
    assert _count_rows(pg_conn, "session_store_frames", sid) == 0
    assert _count_rows(pg_conn, "visual_observations", sid) == 0


def test_session_metadata_delete_cascades_store_frames(pg_conn) -> None:
    """Registry DELETE assistant_sessions must CASCADE session_store_frames (migration 0006)."""
    sid = uuid4()
    insert_assistant_session(pg_conn, sid)
    sql = PsycopgSqlConnection(pg_conn)
    store = PostgresSessionStore(sql, max_frames_per_session=10)
    store.add_frame(sample_evidence(session_id=sid, captured_at=T0))
    pg_conn.commit()
    assert _count_rows(pg_conn, "session_store_frames", sid) == 1
    with pg_conn.cursor() as cur:
        cur.execute("DELETE FROM assistant_sessions WHERE session_id = %s", (str(sid),))
    pg_conn.commit()
    assert _count_rows(pg_conn, "session_store_frames", sid) == 0


def test_purge_derived_evidence_idempotent_on_empty_session(pg_conn, pg_sql) -> None:
    sid = uuid4()
    insert_assistant_session(pg_conn, sid)
    pg_conn.commit()
    store = PostgresSessionStore(pg_sql, max_frames_per_session=5)
    memory = PostgresVisualMemory(pg_sql)
    first = purge_derived_evidence(sid, store, memory, ingestion=None)
    second = purge_derived_evidence(sid, store, memory, ingestion=None)
    pg_conn.commit()
    assert first.complete and second.complete
    assert second.frames_removed == 0
    assert second.visual_memory_removed == 0


def test_delete_frames_does_not_touch_other_sessions(pg_conn, pg_sql) -> None:
    a, b = uuid4(), uuid4()
    insert_assistant_session(pg_conn, a)
    insert_assistant_session(pg_conn, b)
    pg_conn.commit()
    store = PostgresSessionStore(pg_sql, max_frames_per_session=10)
    store.add_frame(sample_evidence(frame_id=uuid4(), session_id=a, captured_at=T0))
    store.add_frame(sample_evidence(frame_id=uuid4(), session_id=b, captured_at=T0))
    pg_conn.commit()
    store.delete_frames(a)
    pg_conn.commit()
    assert _count_rows(pg_conn, "session_store_frames", a) == 0
    assert _count_rows(pg_conn, "session_store_frames", b) == 1


def test_purge_derived_evidence_idempotent_on_empty_session(pg_conn, pg_sql) -> None:
    sid = uuid4()
    insert_assistant_session(pg_conn, sid)
    pg_conn.commit()
    store = PostgresSessionStore(pg_sql, max_frames_per_session=5)
    memory = PostgresVisualMemory(pg_sql)
    first = purge_derived_evidence(sid, store, memory, ingestion=None)
    second = purge_derived_evidence(sid, store, memory, ingestion=None)
    pg_conn.commit()
    assert first.complete and second.complete
    assert second.frames_removed == 0
    assert second.visual_memory_removed == 0


def test_delete_frames_does_not_touch_other_sessions(pg_conn, pg_sql) -> None:
    a, b = uuid4(), uuid4()
    insert_assistant_session(pg_conn, a)
    insert_assistant_session(pg_conn, b)
    pg_conn.commit()
    store = PostgresSessionStore(pg_sql, max_frames_per_session=10)
    store.add_frame(sample_evidence(frame_id=uuid4(), session_id=a, captured_at=T0))
    store.add_frame(sample_evidence(frame_id=uuid4(), session_id=b, captured_at=T0))
    pg_conn.commit()
    store.delete_frames(a)
    pg_conn.commit()
    assert _count_rows(pg_conn, "session_store_frames", a) == 0
    assert _count_rows(pg_conn, "session_store_frames", b) == 1
