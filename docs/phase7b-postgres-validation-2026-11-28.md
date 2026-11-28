# Phase 7B checkpoint — PostgreSQL activation and validation

Branch: `feature/multimedia-db-validation`. Development/test only. No production
code, migrations, dependencies, model settings or Flutter files changed.

## Physical Samsung and dashboard results

User-reported physical Samsung result: **9/9 passed**, including bilingual
detection, Q&A, OCR, history, warnings and acceptable response times. Individual
timings and a mapping of all nine checks were not supplied; no additional
measurements are inferred. These are physical results reported after the local
backend validation below, not newly executed tests during checkpoint saving.

The user also confirmed these dashboard features work:

- Live streaming.
- Bilingual Q&A history.
- Warning timeline and evidence timeline.
- Object filtering and OCR text filtering.

This checkpoint preserves the PostgreSQL launcher, four integration-test files
and this documentation. The previously recorded automated result remains
**121 tests passed** (33 PostgreSQL integration and 88 migration tests).
No additional tests or functionality changes accompany checkpoint saving.

## Container and private configuration

Started the existing `viewsense-postgres-dev` container with `docker start`.
Image: existing `pgvector/pgvector:pg16`; PostgreSQL 16.15; healthy; host port
5433; existing `database_viewsense_pgdata` volume retained. No image pull,
container recreation, database reset or volume deletion was performed.

Before migrating, both `viewsense_dev` and `viewsense_test` had **zero public
tables**. Docker's existing credentials were read privately to set
`DATABASE_URL` in ignored root `.env`. The development URL targets
`127.0.0.1:5433/viewsense_dev`. Ignored `.env.phase7b-test` contains only the
separate `TEST_DATABASE_URL` targeting `127.0.0.1:5433/viewsense_test`.
Neither private file belongs in a commit or report.

## Migrations

Verified the connected development database name and role, then planned against
its actual migration ledger: seven pending migrations, no drift. The CLI dry-run
also passed (that command alone does not connect to PostgreSQL). Applied existing
0001–0007 with their existing checksums; a second apply reported zero pending.
The test harness independently migrated the disposable test database.

## Separate bilingual PostgreSQL launcher

`scripts/start-viewsense-postgres.cmd` was copied from the working external
`C:\viewsense-models\backend-demo312\start-viewsense-stable-bilingual.cmd`.
Only its repository/executable paths and these selectors differ:

```text
SESSION_REGISTRY_BACKEND=postgres
SESSION_STORE_BACKEND=postgres
VISUAL_MEMORY_BACKEND=postgres
```

Line comparison verified every other setting unchanged: YOLO-World, CPU/thread
limits, English/Arabic PaddleOCR, local ViT-B-32 OpenCLIP, multilingual Whisper
Tiny, grounded answers, Arabic draft flag, alerts, video ingestion, cadence,
queues, inference timeout and privacy flags. The launcher's existing LiveKit
address remains `ws://10.0.0.18:7880`; this launcher is specific to this local
installation. It reads the private development database URL through normal
application settings. It does not pull images or run migrations automatically.

Both original bilingual launchers still have SHA256
`F0185CDEB6659DAEB04A5139DC404E09F5C94BA64C62186715E21E232F5CE0BF`.
The separate launcher started successfully with all three PostgreSQL backends;
`GET http://127.0.0.1:8000/api/v1/health` returned HTTP 200, development, status ok.
The smoke-test backend was then stopped to free port 8000; PostgreSQL and the
existing LiveKit container were left running.

## Tests and safeguards

Only `viewsense_test` was used for tests. The documented `test` database name,
localhost allowlist, explicit `VIEWSENSE_PG_INTEGRATION=1` opt-in and matching
host/database SHA256 fingerprint were enabled before running the suite.
Harness truncation and deletion assertions are confined to this disposable DB;
no real session data was used. Suites were run sequentially, not concurrently.
Only synthetic images/text and pre-existing local OpenCLIP weights were used.

Initial existing-suite run: **28 passed, 3 failed**. Two fixtures reused the
same frame UUID across sessions/tests, hitting the intentional frame primary
key conflict behavior. Corrected those fixtures to generate distinct UUIDs.
The third assertion expected only migrations 0001–0005; it now compares all
recorded versions/checksums against the actual existing migration files.
No production behavior was changed to make those assertions pass.

Added `test_backend_process_restart.py`: write through all three real adapters
inside one application lifespan, terminate that interpreter, then boot a second
application process and verify credential authentication, consent, OCR/object
metadata, session-store embedding equality, pgvector embedding retrieval,
time-window inclusion/exclusion and foreign-session isolation. Its write uses
the actual local OpenCLIP provider, not a fabricated vector. Standalone result:
**1 passed**.

Added a retention-boundary test to the existing retention module: expiry retains
metadata until its deadline, then registry purge cascades through credentials,
session frames and visual observations while retaining another not-yet-due
session. Existing tests additionally exercise explicit deletion and idempotent
derived-evidence purge.

An expanded run passed 71 tests but encountered 49 fixture setup errors from
an inaccessible system pytest temporary directory. The final run uses a fresh
workspace `--basetemp` directory; no system-directory permissions were changed.

Final combined result: **121 passed, 0 failed, 0 skipped, 1 warning** in 53.06 s
(33 PostgreSQL integration tests and 88 migration runner/verifier/static tests).
This includes all existing real-OpenCLIP tests, the independent-process restart
test and the retention-boundary test. `git diff --check` passed. Final development
readback confirmed seven valid migration checksums, zero pending migrations,
pgvector 0.8.7, zero sessions and zero visual observations. All synthetic writes
remained in `viewsense_test`.

## Exact local startup

Keep LiveKit running. Stop any backend already using port 8000 before launching
another instance. The original memory launcher remains available unchanged.

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker start viewsense-postgres-dev
& '.\scripts\start-viewsense-postgres.cmd'
```

Migration commands, if needed later, must explicitly load the private URL
because the migration CLI reads the process environment rather than dotenv:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\backend'
$py = 'C:\viewsense-models\backend-demo312\Scripts\python.exe'
@'
import os
from dotenv import dotenv_values
from app.db.migrate import main
os.environ['DATABASE_URL'] = dotenv_values('../.env')['DATABASE_URL']
assert main(['--dry-run']) == 0
assert main(['--apply']) == 0
'@ | & $py -
```

Reproduce the full validation without displaying credentials:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\backend'
$py = 'C:\viewsense-models\backend-demo312\Scripts\python.exe'
@'
import os, uuid, pytest
from dotenv import dotenv_values
from tests.integration.postgresql.pg_safety import compute_fingerprint
os.environ.update(dotenv_values('../.env.phase7b-test'))
os.environ.update(VIEWSENSE_PG_INTEGRATION='1', HF_HUB_OFFLINE='1',
    VIEWSENSE_REAL_OPENCLIP_CHECKPOINT='C:/viewsense-models/openclip/open_clip_pytorch_model.bin',
    OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
os.environ['VIEWSENSE_TEST_DB_FINGERPRINT'] = compute_fingerprint(os.environ['TEST_DATABASE_URL'])
raise SystemExit(pytest.main(['tests/integration/postgresql',
    'tests/test_migration_runner.py', 'tests/test_migration_verifier.py',
    'tests/test_migrations_static.py', '-q', '-ra',
    '--basetemp=../tmp/phase7b-' + uuid.uuid4().hex]))
'@ | & $py -
```

## Limits

Remaining limitations reported for this checkpoint:

- Image persistence.
- Face anonymization.
- Refresh parity.
- 180-second retention.
- Historical-text Q&A.
- Physical semantic search.
- Generative VLM verification.

Passing configurable retention-boundary tests does not establish completion of
the 180-second retention requirement. Existing real-OpenCLIP semantic tests
validate synthetic signs, ranking and eligible historical citations; physical
semantic search remains unverified. The launcher uses grounded answers, so the
reported physical Q&A success does not verify a generative VLM. Restart testing
validates application metadata/vector persistence, not persisted images or
restoration of LiveKit participants. Images remain ephemeral. The physical
results do not establish face anonymization or a navigation-safety guarantee.
The existing Starlette/AnyIO deprecation warning remains. Production PostgreSQL
approval gates remain unchanged. No paid services, downloads, upgrades, merges
or pushes accompany this checkpoint.
