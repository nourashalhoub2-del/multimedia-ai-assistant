"""Real PostgreSQL integration tests (require TEST_DATABASE_URL + Docker harness)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.db.migrate import MigrationError, apply_migrations, load_migration_files
from app.db.migration_verifier import DEFAULT_MIGRATIONS_DIR
from app.db.psycopg_adapter import PsycopgMigrationConnection, connect_migration
from app.services.memory.visual_memory import PostgresVisualMemory
from tests.integration.postgresql.conftest import insert_assistant_session
from tests.test_visual_memory import NOW, evidence, record


def test_connection_and_migrations_idempotent(pg_migrated: str) -> None:
    adapter, conn = connect_migration(pg_migrated)
    try:
        first = apply_migrations(adapter, DEFAULT_MIGRATIONS_DIR)
        conn.commit()
        second = apply_migrations(adapter, DEFAULT_MIGRATIONS_DIR)
        assert second.pending == []
        assert first.pending == []
    finally:
        conn.close()


def test_schema_tables_exist(pg_conn) -> None:
    with pg_conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name IN (
                'schema_migrations', 'assistant_sessions', 'visual_observations',
                'observation_detections', 'observation_ocr_lines',
                'session_store_frames', 'session_qa_records'
              )
            ORDER BY table_name
            """
        )
        names = {row[0] for row in cur.fetchall()}
    assert names == {
        "schema_migrations",
        "assistant_sessions",
        "visual_observations",
        "observation_detections",
        "observation_ocr_lines",
        "session_store_frames",
        "session_qa_records",
    }


def test_migration_checksums_recorded(pg_conn) -> None:
    with pg_conn.cursor() as cur:
        cur.execute("SELECT version, checksum FROM schema_migrations ORDER BY version")
        rows = cur.fetchall()
    assert dict(rows) == {
        migration.version: migration.checksum
        for migration in load_migration_files(DEFAULT_MIGRATIONS_DIR)
    }


def test_pgvector_extension_and_cosine_query(pg_conn) -> None:
    with pg_conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        if cur.fetchone() is None:
            pytest.skip("pgvector extension package not installed on this PostgreSQL image")
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        assert cur.fetchone() is not None
        cur.execute(
            """
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'visual_observations'
              AND column_name = 'clip_embedding'
            """
        )
        assert cur.fetchone() is not None
        anchor = [1.0] + [0.0] * 511
        near = [0.99] + [0.01] + [0.0] * 510
        far = [0.0, 1.0] + [0.0] * 510
        cur.execute(
            "SELECT %s::vector <=> %s::vector, %s::vector <=> %s::vector",
            (str(anchor), str(near), str(anchor), str(far)),
        )
        near_dist, far_dist = cur.fetchone()
    assert near_dist < far_dist


def test_visual_memory_round_trip(pg_conn, pg_sql) -> None:
    sid_a, sid_b = uuid4(), uuid4()
    insert_assistant_session(pg_conn, sid_a)
    insert_assistant_session(pg_conn, sid_b)
    pg_conn.commit()
    memory = PostgresVisualMemory(pg_sql, clock=lambda: NOW)
    ev = evidence(sid_a, labels=("chair",), texts=("EXIT",))
    assert record(memory, ev) is True
    assert record(memory, ev) is False
    pg_conn.commit()
    hits = memory.search(sid_a, "chair")
    assert len(hits) == 1 and hits[0].value == "chair"
    assert memory.search(sid_b, "chair") == []
    recent = memory.recent(sid_a, limit=5)
    assert len(recent) == 1
    assert recent[0].ocr_lines[0].text == "EXIT"
    assert recent[0].detections[0].label == "chair"
    assert memory.delete_session(sid_a) == 1
    pg_conn.commit()
    assert memory.search(sid_a, "chair") == []


def test_persistence_survives_new_connection(pg_migrated: str) -> None:
    import psycopg

    sid = uuid4()
    conn = psycopg.connect(pg_migrated, autocommit=False)
    try:
        insert_assistant_session(conn, sid)
        from app.db.psycopg_adapter import PsycopgSqlConnection

        memory = PostgresVisualMemory(PsycopgSqlConnection(conn), clock=lambda: NOW)
        ev = evidence(sid, texts=("PERSIST",))
        record(memory, ev)
        conn.commit()
    finally:
        conn.close()
    conn2 = psycopg.connect(pg_migrated, autocommit=False)
    try:
        memory2 = PostgresVisualMemory(PsycopgSqlConnection(conn2), clock=lambda: NOW)
        hits = memory2.search(sid, "PERSIST")
        assert len(hits) == 1
    finally:
        conn2.close()


def test_invalid_credentials_refused() -> None:
    url = (
        "postgresql://viewsense:wrong_password@127.0.0.1:5433/viewsense_test"
    )
    import psycopg

    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(url, connect_timeout=3)


def test_checksum_drift_refused(pg_migrated: str) -> None:
    import psycopg

    conn = psycopg.connect(pg_migrated, autocommit=False)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE schema_migrations SET checksum = %s WHERE version = '0001'",
                ("0" * 64,),
            )
        adapter = PsycopgMigrationConnection(conn)
        with pytest.raises(MigrationError, match="checksum drift"):
            apply_migrations(adapter, DEFAULT_MIGRATIONS_DIR)
    finally:
        conn.rollback()
        conn.close()
