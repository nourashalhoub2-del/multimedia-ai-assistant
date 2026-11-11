"""PostgreSQL adapters for the plain-SQL migration runner and visual memory store.

Uses psycopg 3 (optional dependency). Credentials come from DATABASE_URL /
TEST_DATABASE_URL only; never log connection strings.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

from app.db.migrate import MigrationConnection


class PsycopgMigrationConnection:
    """``MigrationConnection`` over one psycopg connection (autocommit off)."""

    def __init__(self, connection: Any) -> None:
        self._conn = connection

    def applied_migrations(self) -> dict[str, str | None]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'schema_migrations'
                """
            )
            if cur.fetchone() is None:
                return {}
            cur.execute("SELECT version, checksum FROM schema_migrations ORDER BY version")
            return {row[0]: row[1] for row in cur.fetchall()}

    def execute_migration(self, version: str, sql: str) -> None:
        del version
        with self._conn.cursor() as cur:
            cur.execute(sql)

    def supports_checksums(self) -> bool:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = 'schema_migrations'
                  AND column_name = 'checksum'
                """
            )
            return cur.fetchone() is not None

    def record_checksums(self, checksums: dict[str, str]) -> None:
        with self._conn.cursor() as cur:
            for version, checksum in checksums.items():
                cur.execute(
                    """
                    UPDATE schema_migrations
                    SET checksum = %s
                    WHERE version = %s AND checksum IS NULL
                    """,
                    (checksum, version),
                )


class PsycopgSqlConnection:
    """Minimal port for ``PostgresVisualMemory`` (parameterised queries only)."""

    def __init__(self, connection: Any) -> None:
        self._conn = connection

    def execute(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self._conn.cursor() as cur:
            cur.execute(sql, params)
            if cur.description is None:
                return []
            return list(cur.fetchall())

    @contextmanager
    def transaction(self):
        with self._conn.transaction():
            yield


def connect_migration(url: str) -> MigrationConnection:
    import psycopg

    conn = psycopg.connect(url, autocommit=False)
    return PsycopgMigrationConnection(conn), conn


def connect_sql(url: str) -> tuple[PsycopgSqlConnection, Any]:
    import psycopg

    conn = psycopg.connect(url, autocommit=False)
    return PsycopgSqlConnection(conn), conn
