# PostgreSQL integration test harness (Tasks 25, 40, 66)

## Safety rules

- Use **only** the dedicated variable `TEST_DATABASE_URL`.
- **Never** point tests at a production or shared developer database.
- Database **name must contain `test`** (e.g. `viewsense_test`) — enforced in `conftest.py` before any truncate.
- Tests **truncate** app tables per test — do not run against data you cannot lose.
- No Docker volume deletes or migration checksum rewrites from this harness.

## Prerequisites

1. PostgreSQL 16+ with **pgvector** (see `database/docker-compose.yml` — team must start stack explicitly; **no automatic pull** in CI scripts).
2. Empty database, e.g. `viewsense_test`.
3. Migrations applied once: `python -m app.db.migrate --apply` with `DATABASE_URL` or harness applies via `pg_migrated` fixture.

## Environment (fail closed)

All of the following are **required** before any destructive integration test runs:

| Variable | Purpose |
|----------|---------|
| `TEST_DATABASE_URL` | Disposable DB only; name must contain `test` |
| `VIEWSENSE_PG_INTEGRATION=1` | Explicit opt-in to truncate tables |
| `VIEWSENSE_TEST_DB_FINGERPRINT` | SHA256(host/db) prefix — run `python scripts/pg_test_fingerprint.py` |
| `VIEWSENSE_TEST_DB_ALLOWED_HOSTS` | Optional; default `127.0.0.1,localhost,::1` |

```bash
export TEST_DATABASE_URL=postgresql://viewsense:viewsense@127.0.0.1:5432/viewsense_test
export VIEWSENSE_PG_INTEGRATION=1
export VIEWSENSE_TEST_DB_FINGERPRINT=$(python scripts/pg_test_fingerprint.py | cut -d= -f2)
```

## Run

```bash
cd backend
pytest tests/integration/postgresql/ -q
pytest tests/integration/postgresql/test_postgres_retention_deletion.py -q
```

Without `TEST_DATABASE_URL`, tests are **skipped** (status: **NOT RUN**).

## Covered tasks

| Task | Test module |
|------|-------------|
| **25/66** | `test_postgres_retention_deletion.py`, `test_postgres_session_store.py` |
| **40** | `test_e2e_semantic_qa_http.py` (when present), semantic PG markers |
| **4** | `test_postgresql_harness.py` |

## Runtime status (audit machine)

`TEST_DATABASE_URL` **unset** → all `@pytest.mark.postgresql` tests **skipped**.
