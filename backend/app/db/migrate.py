"""Plain-SQL migration runner core (PROPOSED: decision P2-A, pending approval).

Driver-independent: the database is reached only through ``MigrationConnection``,
so the planning and safety rules are unit-tested without PostgreSQL. No real
connection adapter exists yet. It needs the approved driver (P1) and a
provisioned instance (P6), and must not be described as working until it has run
against real PostgreSQL (docs/session-persistence-retention-plan.md §6).

Safety rules enforced before anything is executed:
  * the dry-run verifier must pass for every file on disk;
  * every applied version must still exist on disk;
  * an applied migration whose stored checksum differs from the file is refused
    (applied files must never be edited);
  * pending versions must all be newer than the newest applied version;
  * checksums use LF-normalized UTF-8 text, so CRLF checkouts (git autocrlf on
    Windows) and LF checkouts hash identically.

Usage (from backend/):
    python -m app.db.migrate --dry-run   # plan against an empty database; no connection
    python -m app.db.migrate --apply     # requires DATABASE_URL and psycopg (local harness)
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from app.db.migration_verifier import (
    DEFAULT_MIGRATIONS_DIR,
    migration_checksum,
    verify_migrations,
)


class MigrationError(RuntimeError):
    pass


class MigrationConnection(Protocol):
    def applied_migrations(self) -> dict[str, str | None]:
        """version -> stored checksum (None if not recorded). {} for an empty database."""
        ...

    def execute_migration(self, version: str, sql: str) -> None:
        """Execute one migration file (it contains its own BEGIN/COMMIT)."""
        ...

    def supports_checksums(self) -> bool:
        """True once schema_migrations has a checksum column (migration 0002)."""
        ...

    def record_checksums(self, checksums: dict[str, str]) -> None:
        """Store checksums for versions whose stored checksum is NULL only."""
        ...


@dataclass(frozen=True)
class MigrationFile:
    version: str
    path: Path
    checksum: str


@dataclass
class MigrationPlan:
    pending: list[MigrationFile] = field(default_factory=list)
    verified_applied: list[str] = field(default_factory=list)
    unrecorded_checksums: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def load_migration_files(directory: Path) -> list[MigrationFile]:
    files = []
    for path in sorted(directory.glob("*.sql")):
        files.append(
            MigrationFile(
                version=path.name[:4], path=path, checksum=migration_checksum(path.read_bytes())
            )
        )
    return files


def plan_migrations(directory: Path, applied: dict[str, str | None]) -> MigrationPlan:
    plan = MigrationPlan()
    verification = verify_migrations(directory)
    if not verification.ok:
        plan.errors.append("dry-run verification failed; nothing will be applied")
        plan.errors += verification.errors
        plan.errors += [f"{m.file}: {e}" for m in verification.migrations for e in m.errors]
        return plan

    files = {f.version: f for f in load_migration_files(directory)}
    for version, stored in sorted(applied.items()):
        file = files.get(version)
        if file is None:
            plan.errors.append(f"applied migration {version} is missing on disk")
            continue
        if stored is None:
            plan.unrecorded_checksums.append(version)
        elif stored != file.checksum:
            plan.errors.append(
                f"checksum drift for applied migration {version}: applied files must not be edited"
            )
            continue
        plan.verified_applied.append(version)

    newest_applied = max(applied, default="0000")
    for version in sorted(files):
        if version in applied:
            continue
        if version < newest_applied:
            plan.errors.append(
                f"pending migration {version} is older than applied {newest_applied} (out of order)"
            )
        plan.pending.append(files[version])
    return plan


def apply_migrations(
    connection: MigrationConnection, directory: Path = DEFAULT_MIGRATIONS_DIR
) -> MigrationPlan:
    """Apply pending migrations in order, then backfill missing checksums."""
    plan = plan_migrations(directory, connection.applied_migrations())
    if not plan.ok:
        raise MigrationError("; ".join(plan.errors))
    for migration in plan.pending:
        connection.execute_migration(
            migration.version, migration.path.read_text(encoding="utf-8")
        )
    if connection.supports_checksums():
        files = {f.version: f.checksum for f in load_migration_files(directory)}
        to_record = plan.unrecorded_checksums + [m.version for m in plan.pending]
        if to_record:
            connection.record_checksums({v: files[v] for v in to_record})
    return plan


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ViewSense plain-SQL migration runner (proposed)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="plan against an empty database")
    mode.add_argument("--apply", action="store_true", help="apply pending migrations to DATABASE_URL")
    parser.add_argument("--dir", type=Path, default=DEFAULT_MIGRATIONS_DIR)
    args = parser.parse_args(argv)

    if args.apply:
        import importlib
        import importlib.util
        import os

        url = os.environ.get("DATABASE_URL", "").strip()
        if not url:
            print("ERROR: DATABASE_URL is not set. Nothing was executed.")
            return 2
        if importlib.util.find_spec("psycopg") is None:
            print(
                "ERROR: psycopg is not installed. Install backend requirements "
                "(psycopg[binary]) for --apply."
            )
            return 2
        connect_migration = importlib.import_module(
            "app.db.psycopg_adapter"
        ).connect_migration

        adapter, conn = connect_migration(url)
        try:
            plan = apply_migrations(adapter, args.dir)
        except MigrationError as exc:
            conn.rollback()
            print(f"ERROR: {exc}")
            return 1
        else:
            conn.commit()
        finally:
            conn.close()
        print(f"APPLIED {len(plan.pending)} migration(s) to PostgreSQL")
        for migration in plan.pending:
            print(f"  applied {migration.path.name} checksum(lf)={migration.checksum}")
        for error in plan.errors:
            print(f"  ERROR: {error}")
        print("RESULT: PASS (executed on PostgreSQL)")
        return 0 if plan.ok else 1

    plan = plan_migrations(args.dir, applied={})
    print("DRY RUN - planned against an EMPTY database; no connection attempted")
    for migration in plan.pending:
        print(f"  would apply {migration.path.name} checksum(lf)={migration.checksum}")
    for error in plan.errors:
        print(f"  ERROR: {error}")
    print("RESULT: " + ("PASS (plan only; NOT executed on PostgreSQL)" if plan.ok else "FAIL"))
    return 0 if plan.ok else 1


if __name__ == "__main__":
    sys.exit(main())
