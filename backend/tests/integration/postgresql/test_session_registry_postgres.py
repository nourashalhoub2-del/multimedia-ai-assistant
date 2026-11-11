"""PostgreSQL SessionRegistry contract and restart tests (Task 4)."""

from __future__ import annotations

import pytest

from app.db.psycopg_adapter import PsycopgSqlConnection, connect_sql
from app.schemas.sessions import ConsentInput
from app.services.sessions.postgres_registry import PostgresSessionRegistry

pytestmark = pytest.mark.postgresql

CONSENT = ConsentInput(policy_version="test-v1", camera=True, live_stream=True)
SESSION_TTL = 3600
VIEWER_TTL = 600
MAX_VIEWERS = 2


@pytest.fixture
def pg_registry(pg_conn, fake_clock) -> PostgresSessionRegistry:
    return PostgresSessionRegistry(
        PsycopgSqlConnection(pg_conn),
        pg_conn,
        session_ttl_seconds=SESSION_TTL,
        viewer_grant_ttl_seconds=VIEWER_TTL,
        max_viewer_grants=MAX_VIEWERS,
        metadata_retention_seconds=3600,
        clock=fake_clock,
    )


def test_postgres_create_and_authenticate_owner(pg_registry: PostgresSessionRegistry) -> None:
    session, credential = pg_registry.create_session(CONSENT)
    principal = pg_registry.authenticate(credential.access_token)
    assert principal.session_id == session.session_id
    assert principal.role == "owner"


def test_postgres_end_revokes_credentials(pg_registry: PostgresSessionRegistry) -> None:
    session, credential = pg_registry.create_session(CONSENT)
    pg_registry.end_session(session.session_id)
    with pytest.raises(Exception):
        pg_registry.authenticate(credential.access_token)


def test_postgres_session_survives_registry_reconnect(pg_migrated: str, fake_clock) -> None:
    adapter1, conn1 = connect_sql(pg_migrated)
    reg1 = PostgresSessionRegistry(
        adapter1,
        conn1,
        session_ttl_seconds=SESSION_TTL,
        viewer_grant_ttl_seconds=VIEWER_TTL,
        max_viewer_grants=MAX_VIEWERS,
        metadata_retention_seconds=3600,
        clock=fake_clock,
    )
    session, credential = reg1.create_session(CONSENT)
    reg1.close()
    adapter2, conn2 = connect_sql(pg_migrated)
    reg2 = PostgresSessionRegistry(
        adapter2,
        conn2,
        session_ttl_seconds=SESSION_TTL,
        viewer_grant_ttl_seconds=VIEWER_TTL,
        max_viewer_grants=MAX_VIEWERS,
        metadata_retention_seconds=3600,
        clock=fake_clock,
    )
    principal = reg2.authenticate(credential.access_token)
    assert principal.session_id == session.session_id
    reg2.close()
