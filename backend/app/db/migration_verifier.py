"""Dry-run verifier for database/migrations/*.sql.

Parses and plans migrations WITHOUT connecting to any database and without
executing SQL. It fails closed: any statement outside a small allowlist is an
error. Passing this verifier does NOT prove the SQL runs on PostgreSQL; that
requires applying it to a real instance (docs/session-persistence-retention-plan.md).

Usage:
    python -m app.db.migration_verifier [--dir PATH] [--json]
Exit code 0 when every migration passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "database" / "migrations"

_FILE_NAME = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
_IDENT = r"[a-z_][a-z0-9_]*"

# Column names that would indicate raw media, biometric data or plaintext secrets.
FORBIDDEN_COLUMN_NAMES = frozenset(
    {
        "image",
        "image_bytes",
        "image_base64",
        "frame_bytes",
        "frame_image",
        "audio",
        "audio_bytes",
        "video",
        "video_bytes",
        "blob",
        "media",
        "media_bytes",
        "access_token",
        "token",
        "token_plaintext",
        "password",
        "secret",
        "api_secret",
    }
)
_FORBIDDEN_COLUMN_PREFIXES = ("face_",)

_CONSTRAINT_KEYWORDS = ("constraint", "primary", "unique", "check", "foreign", "exclude")


def migration_checksum(raw: bytes) -> str:
    """SHA-256 of the file with CRLF/CR normalized to LF (line-ending independent).

    Shared by the dry-run verifier and the migration runner, so CRLF checkouts
    (git autocrlf on Windows) and LF checkouts produce the same checksum.
    """
    normalized = raw.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return hashlib.sha256(normalized).hexdigest()


class MigrationParseError(ValueError):
    pass


@dataclass
class PlannedStatement:
    kind: str
    name: str | None = None
    target: str | None = None


@dataclass
class MigrationReport:
    file: str
    version: str | None
    sha256: str
    statements: list[PlannedStatement] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class VerificationReport:
    directory: str
    migrations: list[MigrationReport] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and all(m.ok for m in self.migrations)

    def to_dict(self) -> dict[str, object]:
        return {
            "directory": self.directory,
            "ok": self.ok,
            "dry_run": True,
            "database_contacted": False,
            "errors": self.errors,
            "migrations": [asdict(m) | {"ok": m.ok} for m in self.migrations],
        }


# ----- lexing ---------------------------------------------------------------


def split_statements(sql: str) -> list[str]:
    """Split SQL on top-level semicolons, removing comments.

    Supports single-quoted literals ('' escapes), ``--`` and ``/* */`` comments.
    Dollar-quoted bodies and double-quoted identifiers are rejected (fail closed).
    """
    statements: list[str] = []
    buf: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
            end = sql.find("\n", i)
            i = n if end == -1 else end
            buf.append(" ")
            continue
        if ch == "/" and nxt == "*":
            end = sql.find("*/", i + 2)
            if end == -1:
                raise MigrationParseError("unterminated block comment")
            i = end + 2
            buf.append(" ")
            continue
        if ch == "'":
            j = i + 1
            while True:
                if j >= n:
                    raise MigrationParseError("unterminated string literal")
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            buf.append(sql[i : j + 1])
            i = j + 1
            continue
        if ch == "$" and re.match(r"\$[A-Za-z_]*\$", sql[i:]):
            raise MigrationParseError("dollar-quoted bodies are not allowed")
        if ch == '"':
            raise MigrationParseError("quoted identifiers are not allowed")
        if ch == ";":
            stmt = " ".join("".join(buf).split())
            if stmt:
                statements.append(stmt)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = " ".join("".join(buf).split())
    if tail:
        raise MigrationParseError(f"trailing statement without semicolon: {tail[:40]!r}")
    return statements


def _strip_literals(text: str) -> str:
    return re.sub(r"'(?:[^']|'')*'", "''", text)


def _split_top_level(body: str) -> list[str]:
    parts, depth, buf, in_quote = [], 0, [], False
    for ch in body:
        if ch == "'":
            in_quote = not in_quote
        if not in_quote:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 0:
                parts.append("".join(buf).strip())
                buf = []
                continue
        buf.append(ch)
    if "".join(buf).strip():
        parts.append("".join(buf).strip())
    return parts


def _outer_parenthesized(text: str) -> str:
    start = text.find("(")
    if start == -1 or not text.rstrip().endswith(")"):
        raise MigrationParseError("expected a parenthesized definition")
    return text[start + 1 : text.rstrip().rfind(")")]


# ----- verification ---------------------------------------------------------


@dataclass
class _Catalog:
    tables: dict[str, str] = field(default_factory=dict)  # name -> defining version
    indexes: dict[str, str] = field(default_factory=dict)
    constraints: dict[str, str] = field(default_factory=dict)
    extensions: set[str] = field(default_factory=set)


def _check_table(
    stmt_lower: str, name: str, version: str, catalog: _Catalog, errors: list[str]
) -> list[str]:
    body = _outer_parenthesized(stmt_lower[stmt_lower.index(name) + len(name) :])
    columns: list[str] = []
    has_pk = False
    references: list[str] = []
    for item in _split_top_level(body):
        words = item.split()
        if not words:
            continue
        literal_free = _strip_literals(item)
        if "primary key" in literal_free:
            has_pk = True
        references += re.findall(rf"\breferences\s+({_IDENT})", literal_free)
        if words[0] in _CONSTRAINT_KEYWORDS:
            if words[0] == "constraint":
                if len(words) < 2:
                    errors.append(f"{name}: unnamed CONSTRAINT clause")
                    continue
                cname = words[1]
                if cname in catalog.constraints:
                    errors.append(
                        f"constraint {cname} already defined in {catalog.constraints[cname]}"
                    )
                catalog.constraints[cname] = version
            continue
        column = words[0]
        if not re.fullmatch(_IDENT, column):
            errors.append(f"{name}: invalid column name {column!r}")
            continue
        if column in columns:
            errors.append(f"{name}: duplicate column {column}")
        columns.append(column)
        if column in FORBIDDEN_COLUMN_NAMES or column.startswith(_FORBIDDEN_COLUMN_PREFIXES):
            errors.append(f"{name}: forbidden media/biometric/secret column {column}")
        if len(words) > 1 and words[1] in {"bytea"}:
            errors.append(f"{name}: binary column {column} (bytea) is not allowed")
    if not has_pk:
        errors.append(f"{name}: table has no PRIMARY KEY")
    for target in references:
        if target not in catalog.tables and target != name:
            errors.append(f"{name}: REFERENCES unknown table {target}")
    return references


def _verify_file(path: Path, catalog: _Catalog) -> MigrationReport:
    raw = path.read_bytes()
    report = MigrationReport(
        file=path.name, version=None, sha256=migration_checksum(raw)
    )
    match = _FILE_NAME.match(path.name)
    if not match:
        report.errors.append("file name must match NNNN_lowercase_name.sql")
        return report
    version = match.group(1)
    report.version = version
    if raw.startswith(b"\xef\xbb\xbf"):
        report.errors.append("file must not start with a UTF-8 BOM")
    try:
        text = raw.decode("utf-8")
        statements = split_statements(text)
    except (UnicodeDecodeError, MigrationParseError) as exc:
        report.errors.append(f"parse error: {exc}")
        return report

    if not statements or statements[0].upper() != "BEGIN":
        report.errors.append("first statement must be BEGIN")
    if not statements or statements[-1].upper() != "COMMIT":
        report.errors.append("last statement must be COMMIT")

    version_recorded = False
    for index, stmt in enumerate(statements):
        lower = stmt.lower()
        upper_free = _strip_literals(lower)
        if lower in ("begin", "commit"):
            if 0 < index < len(statements) - 1:
                report.errors.append(f"nested transaction control: {stmt}")
            report.statements.append(PlannedStatement(kind=lower.upper()))
            continue

        m = re.fullmatch(rf"create table if not exists ({_IDENT}) \(.*\)", lower)
        if m:
            name = m.group(1)
            if name in catalog.tables:
                report.errors.append(f"table {name} already created in {catalog.tables[name]}")
            try:
                refs = _check_table(lower, name, version, catalog, report.errors)
            except MigrationParseError as exc:
                report.errors.append(f"{name}: {exc}")
                refs = []
            catalog.tables[name] = version
            report.statements.append(
                PlannedStatement(kind="CREATE TABLE", name=name, target=",".join(refs) or None)
            )
            continue

        m = re.fullmatch(
            rf"create (?:unique )?index if not exists ({_IDENT}) on ({_IDENT}) \(.*\)", lower
        )
        if m:
            name, table = m.groups()
            if name in catalog.indexes or name in catalog.constraints:
                report.errors.append(f"index {name} already defined")
            if table not in catalog.tables:
                report.errors.append(f"index {name} on unknown table {table}")
            catalog.indexes[name] = version
            report.statements.append(PlannedStatement(kind="CREATE INDEX", name=name, target=table))
            continue

        m = re.fullmatch(
            rf"alter table ({_IDENT}) add column if not exists ({_IDENT}) (.+)", lower
        )
        if m:
            table, column, definition = m.groups()
            if table not in catalog.tables:
                report.errors.append(f"ALTER TABLE on unknown table {table}")
            if column in FORBIDDEN_COLUMN_NAMES or column.startswith(_FORBIDDEN_COLUMN_PREFIXES):
                report.errors.append(f"{table}: forbidden media/biometric/secret column {column}")
            # Phase 7D authorizes one specific anonymized-image column only.
            private_image = (version == "0009" and table == "visual_observations"
                             and column == "anonymized_jpeg" and definition == "bytea null")
            if definition.split()[0] == "bytea" and not private_image:
                report.errors.append(f"{table}: binary column {column} (bytea) is not allowed")
            if "," in _strip_literals(definition):
                report.errors.append("ALTER TABLE must add exactly one column per statement")
            report.statements.append(
                PlannedStatement(kind="ADD COLUMN", name=column, target=table)
            )
            continue

        m = re.fullmatch(rf"create extension if not exists ({_IDENT})", lower)
        if m:
            catalog.extensions.add(m.group(1))
            report.statements.append(PlannedStatement(kind="CREATE EXTENSION", name=m.group(1)))
            continue

        m = re.fullmatch(
            r"insert into schema_migrations \(version, description\) values "
            r"\('(\d{4})', '(?:[^']|'')*'\) on conflict \(version\) do nothing",
            lower,
        )
        if m:
            if "schema_migrations" not in catalog.tables:
                report.errors.append("schema_migrations insert before the table is created")
            if m.group(1) != version:
                report.errors.append(
                    f"records version {m.group(1)} but file is version {version}"
                )
            version_recorded = True
            report.statements.append(
                PlannedStatement(kind="RECORD VERSION", name=m.group(1), target="schema_migrations")
            )
            continue

        if re.match(r"comment on ", upper_free):
            report.statements.append(PlannedStatement(kind="COMMENT"))
            continue

        report.errors.append(f"statement not allowed in an additive migration: {stmt[:60]!r}")

    if not version_recorded:
        report.errors.append("migration must record its version in schema_migrations")
    return report


def verify_migrations(directory: Path = DEFAULT_MIGRATIONS_DIR) -> VerificationReport:
    report = VerificationReport(directory=str(directory))
    if not directory.is_dir():
        report.errors.append(f"migrations directory not found: {directory}")
        return report
    files = sorted(p for p in directory.iterdir() if p.suffix == ".sql")
    if not files:
        report.errors.append("no migration files found")
        return report

    catalog = _Catalog()
    for path in files:
        report.migrations.append(_verify_file(path, catalog))

    versions = [m.version for m in report.migrations if m.version is not None]
    if len(versions) != len(set(versions)):
        report.errors.append("duplicate migration version numbers")
    expected = [f"{i:04d}" for i in range(1, len(versions) + 1)]
    if sorted(versions) != expected:
        report.errors.append(f"versions must be contiguous from 0001: found {sorted(versions)}")
    return report


def _format_text(report: VerificationReport) -> str:
    lines = [
        f"DRY RUN - no database connection attempted, no SQL executed",
        f"directory: {report.directory}",
    ]
    for m in report.migrations:
        lines.append(f"[{'OK' if m.ok else 'FAIL'}] {m.file} sha256={m.sha256}")
        for s in m.statements:
            detail = " ".join(x for x in (s.name, f"-> {s.target}" if s.target else None) if x)
            lines.append(f"    {s.kind} {detail}".rstrip())
        for e in m.errors:
            lines.append(f"    ERROR: {e}")
    for e in report.errors:
        lines.append(f"ERROR: {e}")
    lines.append("RESULT: " + ("PASS (static plan only; NOT verified on PostgreSQL)" if report.ok else "FAIL"))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, default=DEFAULT_MIGRATIONS_DIR)
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    args = parser.parse_args(argv)
    report = verify_migrations(args.dir)
    print(json.dumps(report.to_dict(), indent=2) if args.json else _format_text(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
