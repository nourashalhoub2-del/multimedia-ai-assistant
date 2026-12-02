"""PostgreSQL adapters for the plain-SQL migration runner and visual memory store.

Uses psycopg 3 (optional dependency). Credentials come from DATABASE_URL /
TEST_DATABASE_URL only; never log connection strings.
"""

from __future__ import annotations

from contextlib import contextmanager
import threading
from typing import Any

from app.db.migrate import MigrationConnection
from app.db.worker import check_sql_cancellation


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


class _TransactionOwnership:
    """One reentrant owner per shared adapter, including nontransactional reads."""

    def __init__(self, timeout: float) -> None:
        self._lock = threading.RLock()
        self._timeout = timeout

    def __enter__(self):
        if not self._lock.acquire(timeout=self._timeout):
            raise TimeoutError("Database ownership wait exceeded")
        return self

    def __exit__(self, *exc):
        self._lock.release()


class PsycopgSqlConnection:
    """Minimal port for ``PostgresVisualMemory`` (parameterised queries only)."""

    def __init__(self, connection: Any, *, ownership_timeout: float = 5) -> None:
        self._conn = connection
        self.ownership_lock = _TransactionOwnership(ownership_timeout)

    def execute(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self.ownership_lock:
            check_sql_cancellation()
            with self._conn.cursor() as cur:
                cur.execute(sql, params)
                if cur.description is None:
                    return []
                return list(cur.fetchall())

    @contextmanager
    def transaction(self):
        with self.ownership_lock:
            # psycopg rolls back for BaseException too (including cancellation).
            with self._conn.transaction():
                check_sql_cancellation()
                yield
                check_sql_cancellation()


def connect_migration(url: str) -> MigrationConnection:
    import psycopg

    conn = psycopg.connect(url, autocommit=False)
    return PsycopgMigrationConnection(conn), conn


def connect_sql(url: str, *, lock_timeout_ms: int = 2000,
                statement_timeout_ms: int = 10000) -> tuple[PsycopgSqlConnection, Any]:
    import psycopg

    if lock_timeout_ms <= 0 or statement_timeout_ms <= 0:
        raise ValueError("SQL timeouts must be positive")
    # Autocommit prevents standalone reads opening implicit outer transactions.
    # Explicit transaction() scopes remain atomic and share the ownership lock.
    conn = psycopg.connect(
        url, autocommit=True, connect_timeout=5, application_name="viewsense",
        options=f"-c lock_timeout={lock_timeout_ms} -c statement_timeout={statement_timeout_ms} "
                "-c idle_in_transaction_session_timeout=15000",
    )
    return PsycopgSqlConnection(conn), conn
