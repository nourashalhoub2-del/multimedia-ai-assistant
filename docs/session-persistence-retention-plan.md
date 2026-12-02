# Session Persistence and Retention Plan

| Field | Value |
|-------|-------|
| **Status** | **Foundation prepared; PostgreSQL persistence NOT implemented and NOT verified.** |
| **Revision** | rev 4, 2026-11-09 (proposed choices recorded; migration runner core and 0002 prepared) |
| **Owner** | Member 3 (backend). Schema review is required from Member 2, the owner of DB and retention (`docs/api-contract.md` §5). |
| **Depends on** | `docs/session-auth-contract.md` (0.2.0-proposed) |

> PostgreSQL persistence must not be described as working until migration 0001 has been applied to a real PostgreSQL instance and the `postgres` registry contract tests pass (§8 gates).

## 1. Scope

Persist session lifecycle, consent history, hashed credentials and retention-audit **metadata**.

**Out of scope:** frames, images, audio, question text, OCR text, embeddings, and any media persistence. `MEDIA_STREAMING_ENABLED` stays `false`, and no ingestion route exists.

## 2. Infrastructure check (2026-11-09, read-only)

| Check | Result | Consequence |
|-------|--------|-------------|
| Docker Desktop | Installed (CLI 29.5.3). `com.docker.service` **Stopped**, StartType **Manual**. WSL distro `docker-desktop` **Stopped**. | No container runtime available. **Not started**: starting it is a user decision (see P6). |
| Docker data | 2.7 GB under `%LOCALAPPDATA%\Docker\wsl` | Existing images and volumes were **not inspected, modified or deleted** |
| Free disk (C:) | **6.0 GB free** (470 GB used) | Tight. The image (~0.1–0.4 GB) plus WSL disk growth fits, but leaves little headroom. Recommend freeing space (≥ 15 GB) before provisioning. **Do not** prune Docker volumes to make room. |
| Memory | 23.7 GB total, 5.0 GB free at check time | One PostgreSQL container (~100–300 MB) is fine |
| Port 5432 | Free | No conflicting local server |
| Native PostgreSQL | Not installed (no service, no `C:\Program Files\PostgreSQL`, no `psql`) | — |

**Conclusion (rev 2):** PostgreSQL **can** be provisioned, but it is **not available now**. Safe provisioning needs a user decision to start Docker Desktop, and free disk space should be raised first.

### 2.1 Reassessment after freeing disk (rev 3, read-only)

| Check | Result |
|-------|--------|
| Free disk (C:) | User reported 15.8 GB; measured **18.3 GB free** (457.7 GB used) at check time |
| Docker disks | `docker_data.vhdx` 2.6 GB, `ext4.vhdx` 0.09 GB (unchanged; not inspected internally) |
| Docker Desktop | Still Stopped (not started, per instruction) |
| Port 5432 | Free |

**Readiness:** disk is now **sufficient** for a dev PostgreSQL container. Provisioning still waits on **user approval of P6** (start Docker Desktop, create a container) and, for code, P1/P2.

### 2.2 Disk budget (estimates; confirm on first pull)

| Item | Expected new storage |
|------|----------------------|
| `postgres:16-alpine` image (tag is part of P6) | ~0.1 GB download, ~0.3 GB unpacked |
| Initialized empty cluster | ~0.05 GB |
| WAL with proposed `-c max_wal_size=256MB` (default would be 1 GB) | up to ~0.3 GB |
| Session metadata (≈ 2 KB per session including consent, credentials, audit and indexes) | ~0.02 GB per 10 000 sessions |
| Container logs (proposed `--log-opt max-size=10m --log-opt max-file=3`) | ≤ 0.03 GB |
| `psycopg[binary]` in the venv (P1) | ~0.01 GB |
| **Expected total** | **~0.5–0.7 GB typical; budget 1.5 GB** |

- **Minimum free disk before provisioning:** **10 GB**. That keeps ≥ 8 GB for Windows, the pagefile, updates and Docker after the 1.5 GB budget. The current 15.8–18.3 GB meets this.
- **Stop rule:** if free space on C: falls below **8 GB**, stop the container. Do not prune images or volumes; remove only this project's container and volume, and only with approval.
- **Note:** Docker's `docker_data.vhdx` grows with writes and does **not** shrink automatically. Deleting data inside the container does not return space to Windows.

## 3. Implemented now (no database required)

| Item | Status | Evidence |
|------|--------|----------|
| Retention purge in the registry contract: `purge_expired(retention_seconds, batch_limit)` | Implemented for **memory** only; tested | `backend/app/services/sessions/registry.py`. The retention period is a **required caller argument with no default**, and **nothing schedules it** (R1 pending). |
| Content-free audit events (`session_created`, `consent_updated`, `session_ended`, `session_expired`, `session_purged`) | Implemented for memory; tested | `RetentionAuditEvent`; details hold only integer counts |
| `purge_after` rule | Implemented as **proposed** (R1b pending) | `max(expires_at, ended_at) + retention` |
| Backend selector `SESSION_REGISTRY_BACKEND=memory\|postgres` | `memory` default; **`postgres` refused at startup** | `backend/app/services/sessions/factory.py` |
| Backend-independent behaviour suite | memory: 21 passed. postgres: **17 explicitly skipped** (not evidence) | `backend/tests/test_session_registry_contract.py` |
| Dry-run migration verifier | Implemented; tested (49 tests); passes on 0001 | `python -m app.db.migration_verifier [--json]` (from `backend/`). It parses, plans and checksums migrations; it **never connects to a database**. |
| Static migration guard (previous increment) | Passing | `backend/tests/test_migrations_static.py` |

### Dry-run verifier rules (fail closed)

- **Allowed statements:**
  - `BEGIN` and `COMMIT`, first and last only;
  - `CREATE TABLE IF NOT EXISTS`;
  - `CREATE [UNIQUE] INDEX IF NOT EXISTS`;
  - `CREATE EXTENSION IF NOT EXISTS`;
  - `ALTER TABLE … ADD COLUMN IF NOT EXISTS`, one column per statement;
  - the version insert into `schema_migrations` with `ON CONFLICT (version) DO NOTHING`;
  - `COMMENT ON`.
- Everything else is rejected, including DROP, TRUNCATE, DELETE, UPDATE, RENAME, ALTER COLUMN, ADD CONSTRAINT, GRANT and plain INSERT.
- **Structural checks:**
  - file names must be `NNNN_name.sql`, contiguous from 0001;
  - UTF-8 without BOM;
  - every migration records its own version;
  - every table has a primary key;
  - FK and index targets must already exist;
  - no duplicate tables, columns or constraint names;
  - no dollar-quoting or quoted identifiers.
- **Privacy checks:** media, biometric and secret column names (e.g. `image_bytes`, `audio`, `access_token`, `face_*`) are rejected, as is any `bytea` column.
- The verifier only checks a whitelist of syntax shapes. It does not prove that types, defaults or CHECK expressions are valid PostgreSQL.

## 4. Pending approvals: exact choices (nothing below is decided)

### P1: Database driver (blocks any PostgreSQL code)

| Option | Pros | Cons |
|--------|------|------|
| **A.** `psycopg[binary]>=3.2,<4` | Sync API matches the current sync routes; maintained; binary wheels for Windows | One new dependency (~3 MB wheel) |
| **B.** `psycopg[binary]` + `psycopg_pool` | Connection pooling for concurrent requests | Two dependencies; more config |
| **C.** `asyncpg` | Fast | Requires async routes and an async registry; larger refactor |
| **D.** SQLAlchemy Core + a driver | Portable, typed SQL | Heavier, extra abstraction |

Recommendation for review: **A**. It is not installed.

### P2: Migration approach

| Option | Notes |
|--------|-------|
| **A.** Plain SQL files + a small in-repo runner | The runner applies files in order inside their own transaction, records `schema_migrations`, refuses to run if the dry-run verifier fails, and stores and compares checksums. **Needs schema change F1 below.** |
| **B.** Alembic | Requires SQLAlchemy; migrations become Python; the existing `.sql` would be wrapped |
| **C.** External tool (e.g. dbmate, Flyway) | No Python dependency, but an extra binary on every developer machine |

**F1 (follow-up to P2-A):** applied-migration checksums need a `checksum char(64)` column in `schema_migrations`. 0001 has never been applied anywhere, so this can either be added to 0001 before first application, or added later as `0002 … ADD COLUMN IF NOT EXISTS`. Decision required.

### P3: Retention periods and rules (Member 2 + 3)

| ID | Question | Proposal (not active) |
|----|----------|-----------------------|
| R1 | Metadata retention after session end or expiry | 24 h |
| R1b | Anchor for ended sessions: `max(expires_at, ended_at)` (current) vs `ended_at` (purges sooner) | Current rule is implemented as proposed. `ended_at` would also require changing the 0001 `purge_after >= expires_at` CHECK before first application. |
| R2 | Retention of `retention_audit_events` | 90 days. **The in-memory audit list currently grows unbounded until restart.** |
| R3 | Purge in-memory frames/history together with the session (D9) | Not implemented |
| R4 | Media (frames, images, audio) | Not stored; remains disabled |
| R5 | Purge schedule and `batch_limit` | *rev 3:* **in-memory** cleanup worker implemented (every 300 s, batch 500, up to 10 batches per run, retention 3600 s; all provisional and configurable, `SESSION_CLEANUP_*`). The durable PostgreSQL schedule is still pending. |

### P4: Schema review (Member 2)

Table and column names, the `assistant_` prefix, ownership, and where pgvector and evidence tables go (`0002+`).

### P5: Session-auth contract approval

D1–D13 in `docs/session-auth-contract.md`; the schema assumes it.

### P6: Provisioning method

| Option | Notes |
|--------|-------|
| **A.** Docker container | User starts Docker Desktop. The container is named and bound to `127.0.0.1` only, with a **new, project-specific named volume**; no existing volume is touched. Example (**not run**): `docker run -d --name viewsense-pg-dev -p 127.0.0.1:5432:5432 --env-file <local untracked file> -v viewsense_pg_dev:/var/lib/postgresql/data --memory 512m --log-opt max-size=10m --log-opt max-file=3 postgres:16-alpine -c max_wal_size=256MB`. Before running, check that the names `viewsense-pg-dev` and `viewsense_pg_dev` do not already exist (`docker ps -a`, `docker volume ls`), so nothing existing is reused or overwritten. Image tag and version are part of the decision. |
| **B.** Native PostgreSQL 16 install | No Docker, but a system-wide service on the laptop |
| **C.** Throwaway test database only | Integration tests use `TEST_DATABASE_URL` pointing at a disposable DB that is created and removed by the test harness. **Never** point it at an existing database. |

The credentials (`DATABASE_URL`, `TEST_DATABASE_URL`) go only in an untracked `.env`, never in the repo.

## 5. Design to implement after approval

- **`PostgresSessionRegistry`**, satisfying the same `SessionRegistry` protocol:
  - **create_session:** one transaction inserts the session, the first consent row, the owner credential hash and a `session_created` audit row.
  - **authenticate:** lookup by `token_sha256` joined with the session; same revoked/ended/expired rules as memory.
  - **update_consent:** append a consent row and a `consent_updated` audit row.
  - **issue_viewer_credential:** `SELECT … FOR UPDATE` on the session row, enforce the limit, increment, insert.
  - **end_session:** set `ended_at` and every `revoked_at`, plus a `session_ended` audit row (first end only).
  - **purge_expired:** batch `DELETE … WHERE purge_after <= now()` (the cascade removes consent and credentials), writing a `session_purged` audit row per session in the same transaction. This is runtime retention deletion, not a migration.
- **Runner** (if P2-A): `python -m app.db.migrate --dry-run|--apply`. `--apply` refuses if the verifier fails or a checksum differs.

## 6. Verification gates (all required before claiming persistence works)

1. PostgreSQL instance provisioned per P6.
2. Migration 0001 applied on an empty DB, then applied again (idempotency), with no errors.
3. Constraint tests on the real DB: rejects `media_persistence = true`, a bad role, a non-hex hash, and `purge_after < expires_at`.
4. The `postgres` parameter of `test_session_registry_contract.py` is un-skipped and all 17 tests pass.
5. A restart test passes: a session and credential survive an app restart with `SESSION_REGISTRY_BACKEND=postgres`.
6. The full backend suite passes with both backends.
7. No plaintext token appears in the DB or logs (an automated check).

## 7. Current security limitations

- Sessions live in memory: lost on restart, and not shared across worker processes. Run a **single** uvicorn worker.
- *rev 3:* expired metadata is now purged automatically, and `POST /sessions` is rate limited with an active-session cap, so memory is bounded. Rate limiting depends on the launch configuration for proxy headers (contract §2.7, D14).
- Already-issued LiveKit tokens cannot be revoked server-side (D6). Streaming stays disabled.
- The dry-run verifier and static tests do not prove PostgreSQL compatibility.

## 10. Next steps for PostgreSQL integration (rev 3)

1. **Approvals:** P6 (start Docker Desktop and create one container plus one new volume, per §4 P6-A), P1 (driver), P2 (migration approach and the F1 checksum column).
2. **Provision** (after approval): confirm free disk ≥ 10 GB, check the names are unused, run the P6-A command, and confirm `pg_isready`.
3. **Install the driver** (after P1): add it to `requirements.txt`, then confirm `pip check` is clean.
4. **Implement:** `PostgresSessionRegistry` + migration runner `--dry-run|--apply`. `--apply` runs the dry-run verifier first.
5. **Verify** the gates in §6: apply 0001 twice, run constraint tests, un-skip the 17 `postgres` contract tests, run the restart test.
6. **Only then** update status to "PostgreSQL persistence verified", and propose the durable retention schedule (R1, R2, R5).

## 11. Proposed technical choices and preparation (rev 4)

The user has **proposed** these choices. They remain **pending team approval**:

| Decision | Proposed choice | Status |
|----------|-----------------|--------|
| P1 driver | `psycopg[binary]` | **Not installed**; no adapter code |
| P2 migrations | Plain versioned SQL with checksums | Runner core implemented against a connection interface (see below) |
| P6 provisioning | Project-specific container bound to 127.0.0.1 | **Not started**: Docker not started, no image pulled, no container or volume created |
| Media | No real media persistence | Enforced: the schema forbids it; no ingestion route |

### Prepared without PostgreSQL

| Item | Evidence | Verified? |
|------|----------|-----------|
| `database/migrations/0002_schema_migrations_checksum.sql` (PROPOSED): `ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum char(64) NULL`; 0001 untouched | Passes the dry-run verifier and the static guard | **Not executed** on PostgreSQL |
| `backend/app/db/migrate.py` runner core | `MigrationConnection` interface. Before anything runs it requires the dry-run verifier to pass, refuses checksum drift, applied files missing on disk and out-of-order pending files, then backfills NULL checksums only. `--dry-run` plans against an empty DB without connecting; `--apply` is refused (exit 2). | Fake-connection tests only (`tests/test_migration_runner.py`, 15) |
| Line-ending-independent checksums | SHA-256 of LF-normalized text. The repository has `core.autocrlf=true` and no `.gitattributes`, so raw checksums would differ between Windows and Linux checkouts. | Tested (CRLF vs LF) |
| Shared checksum rule | `migration_checksum` is shared by the verifier and the runner | Tested |

**Open item (team):** add a `.gitattributes` with `*.sql text eol=lf`? It is not added, because it is a repository-wide setting. Checksum normalization already makes it unnecessary for correctness.

### Still required after approval

1. A psycopg adapter implementing `MigrationConnection`: read `schema_migrations` (empty if the table is absent), execute each file, report `supports_checksums`, and `UPDATE … SET checksum WHERE checksum IS NULL` only.
2. `PostgresSessionRegistry`, then un-skip the 17 contract tests.
3. The §6 gates on a real instance.
