"""Static safety checks for database/migrations (no database required).

These do NOT prove the SQL executes on PostgreSQL; they enforce the
non-destructive / idempotent / no-media rules for every migration file.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "database" / "migrations"
MIGRATION_FILES = sorted(MIGRATIONS_DIR.glob("*.sql"))

DESTRUCTIVE_PATTERNS = {
    "DROP": r"\bDROP\b",
    "TRUNCATE": r"\bTRUNCATE\b",
    "DELETE FROM": r"\bDELETE\s+FROM\b",
    "UPDATE ... SET": r"\bUPDATE\s+\w+\s+SET\b",
    "RENAME": r"\bRENAME\b",
    "ALTER COLUMN ... TYPE": r"\bALTER\s+COLUMN\b[^;]*\bTYPE\b",
}

# Column names that would indicate raw media or plaintext secrets.
FORBIDDEN_COLUMNS = r"\b(image|image_bytes|image_base64|frame_bytes|audio|video|blob|access_token|token_plaintext|password|face_\w+)\b\s+(bytea|text|varchar|jsonb)"


def _sql_without_comments(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return re.sub(r"--[^\n]*", "", text)


def test_migrations_exist_and_are_sequential() -> None:
    assert MIGRATION_FILES, "expected at least one migration"
    numbers = []
    for path in MIGRATION_FILES:
        match = re.fullmatch(r"(\d{4})_[a-z0-9_]+\.sql", path.name)
        assert match, f"bad migration file name: {path.name}"
        numbers.append(int(match.group(1)))
    assert numbers == list(range(1, len(numbers) + 1))


@pytest.mark.parametrize("path", MIGRATION_FILES, ids=lambda p: p.name)
def test_migration_is_not_destructive(path: Path) -> None:
    sql = _sql_without_comments(path).upper()
    for label, pattern in DESTRUCTIVE_PATTERNS.items():
        assert not re.search(pattern, sql), f"{path.name}: contains {label}"


@pytest.mark.parametrize("path", MIGRATION_FILES, ids=lambda p: p.name)
def test_migration_is_idempotent_and_transactional(path: Path) -> None:
    sql = _sql_without_comments(path)
    upper = sql.upper()
    assert upper.strip().startswith("BEGIN;")
    assert upper.strip().endswith("COMMIT;")
    creates = re.findall(r"\bCREATE\s+(?:UNIQUE\s+)?(TABLE|INDEX)\b(?!\s+IF\s+NOT\s+EXISTS)", upper)
    assert creates == [], f"{path.name}: CREATE without IF NOT EXISTS"
    for insert in re.findall(r"\bINSERT\s+INTO\b.*?;", upper, flags=re.S):
        assert "ON CONFLICT" in insert, f"{path.name}: INSERT without ON CONFLICT"


@pytest.mark.parametrize("path", MIGRATION_FILES, ids=lambda p: p.name)
def test_migration_stores_no_media_or_plaintext_secrets(path: Path) -> None:
    sql = _sql_without_comments(path).lower()
    assert not re.search(FORBIDDEN_COLUMNS, sql), f"{path.name}: media/secret column"


def test_session_migration_enforces_privacy_constraints() -> None:
    sql = _sql_without_comments(MIGRATIONS_DIR / "0001_session_consent_auth.sql").lower()
    assert "check (media_persistence = false)" in sql
    assert "token_sha256 ~ '^[0-9a-f]{64}$'" in sql
    assert "check (role in ('owner', 'viewer'))" in sql
    # Audit rows must survive session purge: no FK on retention_audit_events.
    audit = sql[sql.index("create table if not exists retention_audit_events"):]
    audit = audit[: audit.index(");")]
    assert "references" not in audit
