"""Migration runner core against a fake connection (no PostgreSQL, no driver).

Passing these tests shows the planning and safety rules work. It does NOT show
that the SQL runs on PostgreSQL (plan §6 gates).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.db.migrate import (
    MigrationError,
    apply_migrations,
    load_migration_files,
    main,
    migration_checksum,
    plan_migrations,
)
from app.db.migration_verifier import DEFAULT_MIGRATIONS_DIR

HEADER = """BEGIN;
CREATE TABLE IF NOT EXISTS schema_migrations (version varchar(16) PRIMARY KEY, description text NOT NULL);
"""


def _footer(version: str) -> str:
    return (
        "INSERT INTO schema_migrations (version, description) "
        f"VALUES ('{version}', 'x') ON CONFLICT (version) DO NOTHING;\nCOMMIT;\n"
    )


class FakeConnection:
    """Models schema_migrations; the checksum column appears once 0002 is applied."""

    def __init__(self, applied: dict[str, str | None] | None = None, checksums: bool = False):
        self.rows: dict[str, str | None] = dict(applied or {})
        self.has_checksum_column = checksums
        self.executed: list[str] = []

    def applied_migrations(self) -> dict[str, str | None]:
        return dict(self.rows)

    def execute_migration(self, version: str, sql: str) -> None:
        assert sql.lstrip().startswith("--") or sql.lstrip().startswith("BEGIN")
        self.executed.append(version)
        self.rows[version] = None
        if "ADD COLUMN IF NOT EXISTS checksum" in sql:
            self.has_checksum_column = True

    def supports_checksums(self) -> bool:
        return self.has_checksum_column

    def record_checksums(self, checksums: dict[str, str]) -> None:
        assert self.has_checksum_column
        for version, checksum in checksums.items():
            assert self.rows[version] is None, "must only fill NULL checksums"
            self.rows[version] = checksum


def _real_checksums() -> dict[str, str]:
    return {f.version: f.checksum for f in load_migration_files(DEFAULT_MIGRATIONS_DIR)}


# ----- repository migrations ---------------------------------------------------


def test_empty_database_applies_all_in_order_and_records_checksums() -> None:
    conn = FakeConnection()
    plan = apply_migrations(conn)
    assert conn.executed == ["0001", "0002", "0003", "0004", "0005", "0006", "0007"]
    assert [m.version for m in plan.pending] == ["0001", "0002", "0003", "0004", "0005", "0006", "0007"]
    assert conn.rows == _real_checksums()


def test_rerun_is_a_no_op() -> None:
    conn = FakeConnection()
    apply_migrations(conn)
    conn.executed.clear()
    plan = apply_migrations(conn)
    assert conn.executed == [] and plan.pending == []
    assert plan.verified_applied == ["0001", "0002", "0003", "0004", "0005", "0006", "0007"]


def test_pre_checksum_database_is_backfilled() -> None:
    """0001 applied before the checksum column existed (stored NULL)."""
    conn = FakeConnection(applied={"0001": None})
    plan = apply_migrations(conn)
    assert conn.executed == ["0002", "0003", "0004", "0005", "0006", "0007"]
    assert plan.unrecorded_checksums == ["0001"]
    assert conn.rows == _real_checksums()


def test_checksum_drift_is_refused_before_executing_anything() -> None:
    conn = FakeConnection(applied={"0001": "0" * 64}, checksums=True)
    with pytest.raises(MigrationError, match="checksum drift for applied migration 0001"):
        apply_migrations(conn)
    assert conn.executed == []


def test_applied_migration_missing_on_disk_is_refused() -> None:
    conn = FakeConnection(
        applied={"0001": None, "0002": None, "0003": None, "0009": None}, checksums=True
    )
    with pytest.raises(MigrationError, match="0009 is missing on disk"):
        apply_migrations(conn)
    assert conn.executed == []


# ----- synthetic directories ---------------------------------------------------


def _write(tmp_path: Path, files: dict[str, str], *, newline: str = "\n") -> Path:
    for name, text in files.items():
        (tmp_path / name).write_bytes(text.replace("\n", newline).encode("utf-8"))
    return tmp_path


def _three(tmp_path: Path) -> Path:
    return _write(
        tmp_path,
        {
            "0001_a.sql": HEADER + _footer("0001"),
            "0002_b.sql": "BEGIN;\nCREATE TABLE IF NOT EXISTS b (id uuid PRIMARY KEY);\n" + _footer("0002"),
            "0003_c.sql": "BEGIN;\nCREATE TABLE IF NOT EXISTS c (id uuid PRIMARY KEY);\n" + _footer("0003"),
        },
    )


def test_out_of_order_pending_migration_is_refused(tmp_path: Path) -> None:
    directory = _three(tmp_path)
    conn = FakeConnection(applied={"0001": None, "0003": None})
    with pytest.raises(MigrationError, match="0002 is older than applied 0003"):
        apply_migrations(conn, directory)
    assert conn.executed == []


def test_failed_dry_run_verification_blocks_everything(tmp_path: Path) -> None:
    directory = _write(tmp_path, {"0001_a.sql": HEADER + "DROP TABLE x;\n" + _footer("0001")})
    conn = FakeConnection()
    with pytest.raises(MigrationError, match="dry-run verification failed"):
        apply_migrations(conn, directory)
    assert conn.executed == []


def test_without_checksum_column_nothing_is_recorded(tmp_path: Path) -> None:
    directory = _three(tmp_path)  # no migration adds the checksum column
    conn = FakeConnection()
    apply_migrations(conn, directory)
    assert conn.executed == ["0001", "0002", "0003"]
    assert set(conn.rows.values()) == {None}


def test_crlf_and_lf_checkouts_have_identical_checksums(tmp_path: Path) -> None:
    lf_dir = tmp_path / "lf"
    crlf_dir = tmp_path / "crlf"
    lf_dir.mkdir()
    crlf_dir.mkdir()
    text = {"0001_a.sql": HEADER + _footer("0001")}
    _write(lf_dir, text)
    _write(crlf_dir, text, newline="\r\n")
    assert b"\r\n" in (crlf_dir / "0001_a.sql").read_bytes()
    assert load_migration_files(lf_dir)[0].checksum == load_migration_files(crlf_dir)[0].checksum
    # An LF-recorded checksum is accepted for a CRLF checkout (no false drift).
    lf_sum = load_migration_files(lf_dir)[0].checksum
    assert plan_migrations(crlf_dir, {"0001": lf_sum}).ok


def test_checksum_detects_real_content_change() -> None:
    assert migration_checksum(b"BEGIN;\nCOMMIT;\n") != migration_checksum(b"BEGIN;\nCOMMIT; \n")


# ----- CLI and isolation --------------------------------------------------------


def test_cli_dry_run_passes_without_connection(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "no connection attempted" in out
    assert "would apply 0001_session_consent_auth.sql" in out
    assert "would apply 0002_schema_migrations_checksum.sql" in out
    assert "would apply 0003_session_room_generation.sql" in out
    assert "NOT executed on PostgreSQL" in out


def test_cli_apply_is_refused(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    assert main(["--apply"]) == 2
    assert "Nothing was executed" in capsys.readouterr().out


def test_cli_dry_run_fails_on_invalid_directory(tmp_path: Path) -> None:
    _write(tmp_path, {"0001_a.sql": HEADER + "TRUNCATE x;\n" + _footer("0001")})
    assert main(["--dry-run", "--dir", str(tmp_path)]) == 1


def test_runner_imports_no_database_driver() -> None:
    import app.db.migrate as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split(".")[0])
    assert names.isdisjoint({"psycopg", "psycopg2", "asyncpg", "sqlalchemy"})


def test_0002_only_adds_a_nullable_column() -> None:
    sql = (DEFAULT_MIGRATIONS_DIR / "0002_schema_migrations_checksum.sql").read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
    assert "ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum char(64) NULL;" in body
    assert "CREATE TABLE" not in body and "DROP" not in body.upper()


def test_0003_only_adds_a_defaulted_room_generation_column() -> None:
    sql = (DEFAULT_MIGRATIONS_DIR / "0003_session_room_generation.sql").read_text(encoding="utf-8")
    body = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
    assert (
        "ALTER TABLE assistant_sessions ADD COLUMN IF NOT EXISTS room_generation integer "
        "NOT NULL DEFAULT 0 CHECK (room_generation >= 0);"
    ) in body
    assert "DROP" not in body.upper() and "UPDATE " not in body.upper()

