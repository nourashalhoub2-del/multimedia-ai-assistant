"""Fixtures for real PostgreSQL integration tests (TEST_DATABASE_URL only)."""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from tests.integration.postgresql.pg_safety import assert_pg_integration_allowed

from app.db.migrate import apply_migrations
from app.db.migration_verifier import DEFAULT_MIGRATIONS_DIR
from app.db.psycopg_adapter import PsycopgSqlConnection, connect_migration

pytestmark = pytest.mark.postgresql


def _test_database_url() -> str | None:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    return url or None


@pytest.fixture(scope="session")
def pg_available() -> str:
    url = _test_database_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL not set: PostgreSQL integration NOT VERIFIED")
    if not os.environ.get("VIEWSENSE_PG_INTEGRATION", "").strip():
        pytest.skip("VIEWSENSE_PG_INTEGRATION=1 required for destructive PG tests")
    try:
        assert_pg_integration_allowed(url)
    except RuntimeError as exc:
        raise RuntimeError(str(exc)) from exc
    pytest.importorskip("psycopg", reason="psycopg not installed")
    return url


@pytest.fixture(scope="session")
def pg_migrated(pg_available: str):
    adapter, conn = connect_migration(pg_available)
    try:
        apply_migrations(adapter, DEFAULT_MIGRATIONS_DIR)
        conn.commit()
    except Exception as exc:
        conn.rollback()
        message = str(exc).lower()
        if "vector" in message and "extension" in message:
            pytest.skip(
                "Migration 0005 requires pgvector. Switch to image pgvector/pgvector:pg16 "
                "(database/docker-compose.yml), recreate or upgrade the container, then "
                "run `python -m app.db.migrate --apply` on viewsense_test."
            )
        raise
    finally:
        conn.close()
    return pg_available


@pytest.fixture
def pg_conn(pg_migrated: str) -> Generator:
    import psycopg

    conn = psycopg.connect(pg_migrated, autocommit=False)
    try:
        _truncate_app_tables(conn)
        conn.commit()
        yield conn
    finally:
        conn.rollback()
        conn.close()


@pytest.fixture
def pg_sql(pg_conn) -> PsycopgSqlConnection:
    return PsycopgSqlConnection(pg_conn)


def _truncate_app_tables(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            TRUNCATE TABLE
                observation_ocr_lines,
                observation_detections,
                visual_observations,
                session_store_frames,
                session_qa_records,
                session_credentials,
                session_consent_records,
                assistant_sessions,
                retention_audit_events
            RESTART IDENTITY CASCADE
            """
        )


def insert_assistant_session(
    conn,
    session_id: UUID,
    *,
    now: datetime | None = None,
) -> None:
    now = now or datetime.now(timezone.utc)
    expires = now + timedelta(hours=2)
    purge = expires + timedelta(hours=1)
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO assistant_sessions
                (session_id, created_at, expires_at, ended_at, purge_after, viewer_grants_issued, room_generation)
            VALUES (%s, %s, %s, NULL, %s, 0, 0)
            ON CONFLICT (session_id) DO NOTHING
            """,
            (session_id, now, expires, purge),
        )
