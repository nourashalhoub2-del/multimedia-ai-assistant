"""Tests for the dry-run migration verifier (no database involved)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.db.migration_verifier import (
    DEFAULT_MIGRATIONS_DIR,
    MigrationParseError,
    main,
    split_statements,
    verify_migrations,
)

HEADER = """BEGIN;
CREATE TABLE IF NOT EXISTS schema_migrations (
    version varchar(16) PRIMARY KEY,
    description text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);
"""


def _footer(version: str = "0001") -> str:
    return (
        "INSERT INTO schema_migrations (version, description) "
        f"VALUES ('{version}', 'test') ON CONFLICT (version) DO NOTHING;\nCOMMIT;\n"
    )


def _write(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, body in files.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
    return tmp_path


def _errors(tmp_path: Path, files: dict[str, str]) -> list[str]:
    report = verify_migrations(_write(tmp_path, files))
    assert not report.ok
    return report.errors + [e for m in report.migrations for e in m.errors]


def _ok_table(name: str = "things", extra: str = "") -> str:
    return f"CREATE TABLE IF NOT EXISTS {name} (id uuid PRIMARY KEY{extra});\n"


# ----- the real repository migrations ----------------------------------------


def test_repository_migrations_pass_dry_run() -> None:
    report = verify_migrations(DEFAULT_MIGRATIONS_DIR)
    assert report.ok, report.to_dict()
    planned = {(s.kind, s.name) for m in report.migrations for s in m.statements}
    for table in (
        "schema_migrations",
        "assistant_sessions",
        "session_consent_records",
        "session_credentials",
        "retention_audit_events",
    ):
        assert ("CREATE TABLE", table) in planned
    assert ("RECORD VERSION", "0001") in planned
    assert all(len(m.sha256) == 64 for m in report.migrations)


def test_only_phase7d_specific_private_column_can_use_bytea(tmp_path):
    import shutil

    for path in DEFAULT_MIGRATIONS_DIR.glob("*.sql"):
        shutil.copyfile(path, tmp_path/path.name)
    assert verify_migrations(tmp_path).ok
    phase7d = tmp_path / "0009_private_observation_images.sql"
    original = phase7d.read_text(encoding="utf-8")
    phase7d.write_text(original.replace("anonymized_jpeg bytea", "other_payload bytea"), encoding="utf-8")
    assert not verify_migrations(tmp_path).ok


def test_minimal_valid_migration_passes(tmp_path: Path) -> None:
    report = verify_migrations(
        _write(tmp_path, {"0001_init.sql": HEADER + _ok_table() + _footer()})
    )
    assert report.ok, report.to_dict()


def test_additive_add_column_is_allowed(tmp_path: Path) -> None:
    report = verify_migrations(
        _write(
            tmp_path,
            {
                "0001_init.sql": HEADER + _ok_table() + _footer(),
                "0002_add.sql": "BEGIN;\nALTER TABLE things ADD COLUMN IF NOT EXISTS note text NULL;\n"
                + _footer("0002"),
            },
        )
    )
    assert report.ok, report.to_dict()


# ----- destructive / non-additive statements are rejected -------------------


@pytest.mark.parametrize(
    "statement",
    [
        "DROP TABLE things;",
        "DROP INDEX IF EXISTS x;",
        "TRUNCATE things;",
        "DELETE FROM things;",
        "UPDATE things SET id = id;",
        "ALTER TABLE things RENAME TO other;",
        "ALTER TABLE things DROP COLUMN id;",
        "ALTER TABLE things ALTER COLUMN id TYPE text;",
        "ALTER TABLE things ADD CONSTRAINT c CHECK (true);",
        "ALTER TABLE things ADD COLUMN note text;",
        "GRANT ALL ON things TO public;",
        "CREATE TABLE plain (id uuid PRIMARY KEY);",
        "CREATE INDEX plain_idx ON things (id);",
        "INSERT INTO things (id) VALUES ('00000000-0000-4000-8000-000000000000');",
    ],
)
def test_non_additive_statements_rejected(tmp_path: Path, statement: str) -> None:
    errors = _errors(
        tmp_path, {"0001_init.sql": HEADER + _ok_table() + statement + "\n" + _footer()}
    )
    assert any("not allowed" in e for e in errors), errors


def test_comment_mentioning_drop_is_ignored(tmp_path: Path) -> None:
    body = HEADER + "-- never DROP anything\n/* DELETE FROM x; */\n" + _ok_table() + _footer()
    assert verify_migrations(_write(tmp_path, {"0001_init.sql": body})).ok


def test_semicolon_inside_string_literal_not_split() -> None:
    assert split_statements("SELECT 'a;b';SELECT 'it''s';") == ["SELECT 'a;b'", "SELECT 'it''s'"]


# ----- structural rules -------------------------------------------------------


@pytest.mark.parametrize(
    ("files", "needle"),
    [
        ({"0001_init.sql": HEADER.replace("BEGIN;\n", "") + _ok_table() + _footer()}, "first statement must be BEGIN"),
        ({"0001_init.sql": HEADER + _ok_table() + _footer().replace("COMMIT;\n", "")}, "last statement must be COMMIT"),
        ({"0001_init.sql": HEADER + "COMMIT;\nBEGIN;\n" + _ok_table() + _footer()}, "nested transaction"),
        ({"0001_init.sql": HEADER + _ok_table() + "COMMIT;\n"}, "must record its version"),
        ({"0001_init.sql": HEADER + _ok_table() + _footer("0002")}, "records version 0002"),
        ({"0001_init.sql": HEADER + "CREATE TABLE IF NOT EXISTS things (name text NOT NULL);\n" + _footer()}, "no PRIMARY KEY"),
        ({"0001_init.sql": HEADER + _ok_table(extra=", parent uuid REFERENCES missing (id)") + _footer()}, "REFERENCES unknown table missing"),
        ({"0001_init.sql": HEADER + "CREATE INDEX IF NOT EXISTS i ON missing (id);\n" + _footer()}, "unknown table missing"),
        ({"0001_init.sql": HEADER + _ok_table(extra=", id uuid") + _footer()}, "duplicate column"),
        ({"0001_init.sql": HEADER + _ok_table() + _footer(), "0002_again.sql": "BEGIN;\n" + _ok_table() + _footer("0002")}, "already created in 0001"),
        ({"0001_init.sql": HEADER + _ok_table() + _footer(), "0003_gap.sql": "BEGIN;\n" + _ok_table("more") + _footer("0003")}, "contiguous"),
        ({"0001_Init.sql": HEADER + _ok_table() + _footer()}, "file name must match"),
        ({"0001_init.sql": HEADER + "CREATE TABLE IF NOT EXISTS f (id uuid PRIMARY KEY, body text DEFAULT $$x$$);\n" + _footer()}, "dollar-quoted"),
        ({"0001_init.sql": HEADER + "CREATE TABLE IF NOT EXISTS \"T\" (id uuid PRIMARY KEY);\n" + _footer()}, "quoted identifiers"),
        ({"0001_init.sql": HEADER + _ok_table(extra=", note text DEFAULT 'oops") + _footer()}, "unterminated string"),
        ({"0001_init.sql": HEADER + _ok_table() + _footer() + "SELECT 1"}, "trailing statement"),
        (
            {
                "0001_init.sql": HEADER
                + "CREATE TABLE IF NOT EXISTS a (id uuid, CONSTRAINT dup PRIMARY KEY (id));\n"
                + "CREATE TABLE IF NOT EXISTS b (id uuid, CONSTRAINT dup PRIMARY KEY (id));\n"
                + _footer()
            },
            "constraint dup already defined",
        ),
    ],
)
def test_structural_errors(tmp_path: Path, files: dict[str, str], needle: str) -> None:
    errors = _errors(tmp_path, files)
    assert any(needle in e for e in errors), errors


def test_bom_rejected(tmp_path: Path) -> None:
    (tmp_path / "0001_init.sql").write_bytes(
        b"\xef\xbb\xbf" + (HEADER + _ok_table() + _footer()).encode("utf-8")
    )
    report = verify_migrations(tmp_path)
    assert any("BOM" in e for m in report.migrations for e in m.errors)


def test_empty_or_missing_directory(tmp_path: Path) -> None:
    assert "no migration files found" in verify_migrations(tmp_path).errors
    assert not verify_migrations(tmp_path / "absent").ok


# ----- privacy rules ----------------------------------------------------------


@pytest.mark.parametrize(
    "column",
    ["image_bytes bytea", "audio bytea", "access_token text", "face_embedding text", "password text", "thumbnail bytea"],
)
def test_media_biometric_and_secret_columns_rejected(tmp_path: Path, column: str) -> None:
    errors = _errors(
        tmp_path, {"0001_init.sql": HEADER + _ok_table(extra=f", {column}") + _footer()}
    )
    assert any("forbidden" in e or "bytea" in e for e in errors), errors


def test_media_column_rejected_in_add_column(tmp_path: Path) -> None:
    errors = _errors(
        tmp_path,
        {
            "0001_init.sql": HEADER + _ok_table() + _footer(),
            "0002_add.sql": "BEGIN;\nALTER TABLE things ADD COLUMN IF NOT EXISTS frame_bytes bytea;\n"
            + _footer("0002"),
        },
    )
    assert any("forbidden" in e for e in errors), errors


def test_split_statements_rejects_unterminated_comment() -> None:
    with pytest.raises(MigrationParseError):
        split_statements("BEGIN; /* never closed")


# ----- CLI --------------------------------------------------------------------


def test_cli_pass_reports_dry_run(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN - no database connection attempted" in out
    assert "NOT verified on PostgreSQL" in out


def test_cli_json_and_failure_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path, {"0001_init.sql": HEADER + "DROP TABLE x;\n" + _footer()})
    assert main(["--dir", str(tmp_path), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False
    assert data["dry_run"] is True
    assert data["database_contacted"] is False


def test_verifier_module_imports_no_database_driver() -> None:
    import ast

    import app.db.migration_verifier as module

    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in (node.names if isinstance(node, ast.Import) else [ast.alias(node.module or "")])
    }
    assert imported.isdisjoint({"psycopg", "psycopg2", "asyncpg", "sqlalchemy"})
