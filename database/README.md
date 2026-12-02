# PostgreSQL local harness (development + integration tests)

**Scope:** Disposable local PostgreSQL for migrations and visual-memory persistence verification.  
**Not required** for default in-memory API development (`SESSION_REGISTRY_BACKEND=memory`).

## Image

- **PostgreSQL 16 + pgvector** (`pgvector/pgvector:pg16`)
- **pgvector:** required for migration `0005` (CLIP embedding column). Migrations `0001`–`0004` run without it.

## Quick start

From the repository root:

```powershell
cd database
copy .env.example .env
docker compose up -d
docker compose ps
```

Wait until health is `healthy`.

## Connection URLs (defaults)

| Purpose | URL |
|---------|-----|
| Development DB | `postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_dev` |
| Integration tests | `postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_test` |

Set in root `.env` or your shell (never commit passwords):

```env
DATABASE_URL=postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_dev
TEST_DATABASE_URL=postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_test
```

Change credentials via `database/.env` (`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT`).

## Migrations

```powershell
cd backend
$env:DATABASE_URL="postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_dev"
python -m app.db.migrate --dry-run
python -m app.db.migrate --apply
```

`--apply` requires `psycopg` (`pip install -r requirements.txt`).

## Integration tests

```powershell
cd backend
$env:TEST_DATABASE_URL="postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_test"
python -m pytest tests/integration/postgresql -m postgresql -v
```

Tests **skip** when `TEST_DATABASE_URL` is unset (they are not counted as passes).

## Reset test database (does not touch `viewsense_dev`)

```powershell
cd database
docker compose exec postgres psql -U viewsense -d postgres -c "DROP DATABASE IF EXISTS viewsense_test WITH (FORCE);"
docker compose exec postgres psql -U viewsense -d postgres -c "CREATE DATABASE viewsense_test;"
```

Then re-run migrations on the test DB:

```powershell
cd backend
$env:DATABASE_URL=$env:TEST_DATABASE_URL
python -m app.db.migrate --apply
```

## Stop

```powershell
cd database
docker compose down
```

Data for `viewsense_dev` remains in the `viewsense_pgdata` volume until you `docker compose down -v`.

## Verified by this harness

- Migrations `0001`–`0004` apply in order with checksums recorded
- `PostgresVisualMemory` record / search / recent / delete / session isolation
- Persistence across a new DB connection

## Not verified here

- `SESSION_REGISTRY_BACKEND=postgres` (still refused at app startup)
- pgvector / CLIP embeddings
- Production retention jobs on PostgreSQL
