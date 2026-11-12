# ViewSense development handover

Prepared on 2026-11-13 (Asia/Beirut). Work is organized by project steps. Any contributor can continue a step while preserving the existing interfaces, team changes, and verified behavior.

## Where to resume

- Branch: `feature/image-processing`.
- Latest code commit: `44cdb98` (`fix: select matching local PaddleOCR models`). At handover, `HEAD` matched the local `origin/feature/image-processing` ref with zero commits ahead or behind. The code is recorded as pushed in that tracking ref. This check did not contact the remote.
- Before this handover was added, Git showed no staged or unstaged tracked changes. Git could not inspect untracked contents under `backend/test-temp/` because Windows denied access. The handover is a new uncommitted document.
- The branch includes PR #3 at `0062d55`. The follow-up commits are `b2d1fdb` (overexposure regression), `2f8e5bf` (real-vector persistence assertions), `ce9654b` (eight-frame dedup lookback), `ee16f9c` (real multi-image ranking), `5bdd5f2` (storage time bounds), `7e2a253` (question-service time bounds), `7866375` (real historical Q&A), and `44cdb98` (OCR model selection).

Start with [AGENTS.md](../AGENTS.md), the [official 74-task plan](architecture/development-implementation-plan.md), and the [testing and demo plan](architecture/testing-and-demo-plan.md). The [implementation audit](implementation-audit.md), [vision setup guide](vision-model-setup.md), and [checkpoint approval packet](openclip-checkpoint-approval.md) contain older snapshots. Use the results below for the work on this branch.

## What was implemented and verified

| Official task | State at handover | Evidence and remaining work |
|---|---|---|
| **4 — PostgreSQL and pgvector provisioning** | **Verified for local development and tests** | PostgreSQL **16.15** and pgvector **0.8.7** were verified in an isolated local container. The disposable database has migrations **0001–0005** and `visual_observations.clip_embedding` is `vector(512)`. The app still defaults to in-memory storage. |
| **17 — OpenCV preprocessing module** and **18 — Frame quality scoring and deduplication** | **Partial** | The active preprocessing path uses Pillow and NumPy for EXIF orientation, resize, RGB decoding, blur and exposure checks. The added overexposure regression and vision runtime suite ran on generated pixels, with **32 passed, 1 warning** reported. Ingestion has exact byte deduplication and a bounded embedding lookback. OpenCV-specific preprocessing, poor-frame rejection policy, and real-image dedup calibration remain open. |
| **20 — PaddleOCR English pipeline** | **Partial** | Installed CPU PaddlePaddle **3.3.1**, PaddleOCR **3.4.0**, PaddleX **3.4.0**, and OpenCV contrib **4.10.0.84** in a separate Python 3.13 environment. Three inference models are present. The latest real OCR run available for this handover **failed during initialization** with `Model name mismatch`, before inference. Commit `44cdb98` fixes both detector and recognizer selection by reading `Global.model_name` from each local `inference.yml`. PaddleOCR 2.x retains its legacy arguments. After the fix, the fake-runtime and vision unit suites reported **79 passed, 0 failed, 0 skipped, 1 warning**. A post-fix real smoke result is unavailable. Verify text, confidence, and boxes in `FrameEvidence` and record character error rate (CER). |
| **22 — OpenCLIP / CLIP embedding generation** | **Complete for the official embedding and persistence requirement** | Real LAION ViT-B-32 on CPU produced **512 finite values**, L2 norm **1.0000001011**. The separate model load plus first inference took **7.429 seconds**. The real PostgreSQL persistence node reported **1 passed, 1 warning in 19.81 seconds**. It compared the stored vector component by component, verified cosine self-match, and checked session isolation. |
| **24 — Frame metadata persistence** and **25 — Postgres-backed session store adapter** | **Implemented and verified on the tested development path** | The real tests create consented sessions using `PostgresSessionRegistry` and persist derived evidence using `PostgresVisualMemory`. The tests verify embedding writes and retrieval. Broader production rollout, retention policy, and full metadata parity remain separate. |
| **40 — Semantic retrieval and pgvector queries** | **Complete for the official retrieval requirement** | Real multi-image ranking agreed with Python cosine distances and excluded another session's exact match. Both stores filter by `since <= captured_at < until` before ranking and limiting. `QuestionService` passes recognized English and Arabic time windows and preserves unbounded searches and the query anchor. Stage 2 reported **45 passed, 1 skipped, 1 warning**. The latest real bounded ranking run reported **1 passed, 1 warning in 17.80 seconds**. |
| **41 — Image similarity detection in pipeline** | **Partial** | Synthetic tests verify matches at the third and eighth most recent positions, exclusion at the ninth, and session isolation. Focused cases **3 passed**, full file **6 passed**, related vision and ingestion suite **64 passed**. Each run had one warning. Calibrate the current cosine-distance threshold with real OpenCLIP vectors from representative image pairs. |
| **59 — Semantic search and historical question tests** | **Partial** | Real historical Q&A reported **1 passed, 1 warning in 12.86 seconds**. The test uses real OpenCLIP, PostgreSQL, and `QuestionService` with deterministic grounding. It cites the exact eligible older `frame_id` with a score, keeps current context separate, and excludes a closer out-of-window frame and foreign-session matches. This verifies T12's older-frame outcome at the service layer. A real-model delayed HTTP `POST` was not part of that run. **T06 remains pending.** |

The warnings above are the existing Starlette/AnyIO `BlockingPortal` deprecation. The standalone OpenCLIP run also emitted a non-blocking `timm.models.layers` deprecation warning. The local unit-suite skip was a PostgreSQL-gated placeholder. A skip is not a pass. Timings are from individual runs on the original laptop.

## Code and contracts

| Area | Files to inspect |
|---|---|
| OCR and preprocessing | [adapters.py](../backend/app/services/vision/adapters.py), [factory.py](../backend/app/services/vision/factory.py), [decoder.py](../backend/app/services/vision/decoder.py), [pipeline.py](../backend/app/services/vision/pipeline.py), [providers.py](../backend/app/services/vision/providers.py), [real vision smoke tests](../backend/tests/integration/test_vision_models_real.py), [fake provider tests](../backend/tests/test_vision_providers_fake_runtime.py), [vision runtime tests](../backend/tests/test_vision_runtime.py) |
| Embeddings, search, dedup | [OpenCLIP provider](../backend/app/services/vision/embeddings/openclip.py), [embedding protocol](../backend/app/services/vision/embeddings/protocol.py), [visual memory](../backend/app/services/memory/visual_memory.py), [frame ingestion service](../backend/app/services/vision/ingestion.py), [visual-memory tests](../backend/tests/test_visual_memory.py), [dedup tests](../backend/tests/test_embedding_near_duplicate.py) |
| Questions and citations | [QuestionService](../backend/app/services/questions/question_service.py), [intent and time parser](../backend/app/services/grounding/intent.py), [grounded provider](../backend/app/services/vlm/grounded_provider.py), [citation tests](../backend/tests/test_grounding_semantic_citations.py), [workflow tests](../backend/tests/test_workflow_memory_qa.py) |
| PostgreSQL | [Database guide](../database/README.md), [Compose file](../database/docker-compose.yml), [migrations](../database/migrations/), [migration runner](../backend/app/db/migrate.py), [session registry](../backend/app/services/sessions/postgres_registry.py), [rollback-only model tests](../backend/tests/integration/postgresql/test_embedding_persistence.py), [fixture definitions](../backend/tests/integration/postgresql/conftest.py) |
| Interfaces | [API contract](api-contract.md), [API additions and observations](api-additions-2026-11.md), [session authorization](session-auth-contract.md), [development frame ingestion](frame-ingestion-contract.md), [retention plan](session-persistence-retention-plan.md) |

The development upload route is `POST /api/v1/sessions/{session_id}/frames`. It is off by default and requires an authenticated owner and active camera consent when enabled. Keep the default in-memory backend and the existing ingestion gate. The official worker route and live camera-to-worker path are still open integration work. Semantic time bounds constrain retrieved matches. Recent context reaches the answer provider separately, and ordinary `change` citations can fall outside the semantic window. Real YOLO, Arabic OCR, SmolVLM, and the complete phone-to-dashboard flow remain unverified in this handover. No private image, recording, credential, or raw camera data belongs in Git or the disposable test database.

## Local resources outside Git

| Resource | Original machine | Recreate on another machine |
|---|---|---|
| Backend environment | `backend/.venv`, Python **3.13.17**, PyTorch **2.10.0+cpu**, torchvision **0.25.0+cpu**, OpenCLIP **2.26.1**, `psycopg[binary]` **3.2.13** | Create a fresh Windows x64 Python 3.13 venv from your own interpreter. Use the pins below. |
| OpenCLIP checkpoint | `C:\viewsense-models\openclip\open_clip_pytorch_model.bin` | Obtain the approved [LAION ViT-B-32 `laion2b_s34b_b79k` artifact](https://huggingface.co/laion/CLIP-ViT-B-32-laion2B-s34B-b79K/blob/main/open_clip_pytorch_model.bin), listed as MIT. It is **605,219,813 bytes**. Match SHA-256 `1bd3c7172de5b207ceac554f5ab5266166f3b9baccc9af5989bc801016d080ad`. The hash was rechecked at handover. |
| Isolated OCR environment | `D:\viewsense-models\ocr\venv313` | Recreate outside Git from the same Python architecture and OCR pins. Keep it separate from the OpenCLIP environment. |
| Three OCR models | `D:\viewsense-models\ocr\paddlex-cache\official_models\` contains `PP-OCRv5_mobile_det`, `en_PP-OCRv5_mobile_rec`, and `PP-LCNet_x1_0_textline_ori`. Each has `inference.yml`. | Obtain the matching [official inference archives](https://github.com/PaddlePaddle/PaddleOCR/blob/v3.4.0/docs/version3.x/pipeline_usage/OCR.en.md) after approval. Preserve each model's metadata and exact cache folder name. |
| Disposable database | Compose project `viewsense-task22`, container `viewsense-task22-postgres`, volume `viewsense-task22_viewsense_pgdata`, `127.0.0.1:5433/viewsense_test` | Use a new ViewSense-only project and volume. The exact ranking and historical tests expect this loopback port and database name. Keep credentials in your local shell or secret store. |

## PowerShell continuation commands

Run the following in one PowerShell session from your own clone. Replace the paths with directories on your machine. Installation, image pulls, and model downloads require approval. Existing environments and assets can be reused by skipping the setup stages.

### Set paths and prepare an environment only if needed

```powershell
$repo = (Resolve-Path (Read-Host 'Absolute path to your ViewSense clone')).Path
$modelRoot = Read-Host 'Absolute model directory outside the clone'
$ocrRoot = Join-Path $modelRoot 'ocr'
$basePython = Read-Host 'Absolute path to Windows x64 Python 3.13 python.exe'
$backendPython = Join-Path $repo 'backend\.venv\Scripts\python.exe'
$ocrPython = Join-Path $ocrRoot 'venv313\Scripts\python.exe'

& $basePython -B -c "import platform,sys; assert sys.version_info[:2] == (3,13) and platform.machine().upper() == 'AMD64'; print(sys.version)"
if ($LASTEXITCODE -ne 0) { throw 'Expected Windows x64 Python 3.13.' }
$testPackages = @(
    'pytest>=8.3,<9', 'Pillow>=11,<12', 'numpy>=2.1,<3',
    'fastapi>=0.115,<0.116', 'pydantic-settings>=2.6,<3',
    'httpx>=0.27,<0.28', 'livekit-api>=0.8,<1'
)

# Fresh backend environment only
if (Test-Path -LiteralPath $backendPython) { throw 'Backend venv already exists. Skip this setup block.' }
& $basePython -m venv (Join-Path $repo 'backend\.venv')
& $backendPython -m pip install --no-cache-dir --only-binary=:all: --index-url https://download.pytorch.org/whl/cpu 'torch==2.10.0+cpu' 'torchvision==0.25.0+cpu'
if ($LASTEXITCODE -ne 0) { throw 'CPU PyTorch setup failed.' }
& $backendPython -m pip install --no-cache-dir --only-binary=:all: @testPackages 'open-clip-torch==2.26.1' 'psycopg[binary]==3.2.13'
if ($LASTEXITCODE -ne 0) { throw 'Backend test dependency setup failed.' }
& $backendPython -m pip check
```

Run this separate block only for a fresh OCR environment:

```powershell
if (Test-Path -LiteralPath $ocrPython) { throw 'OCR venv already exists. Skip this setup block.' }
New-Item -ItemType Directory -Path $ocrRoot -Force | Out-Null
& $basePython -m venv (Join-Path $ocrRoot 'venv313')
$ocrPackages = @('paddlepaddle==3.3.1', 'paddleocr==3.4.0', 'paddlex[ocr-core]==3.4.0')
& $ocrPython -m pip install --dry-run --no-cache-dir --only-binary=:all: @testPackages @ocrPackages
if ($LASTEXITCODE -ne 0) { throw 'OCR wheel resolution failed.' }
& $ocrPython -m pip install --no-cache-dir --only-binary=:all: @testPackages @ocrPackages
if ($LASTEXITCODE -ne 0) { throw 'OCR dependency setup failed.' }
& $ocrPython -m pip check
```

### Check the approved model assets

Download or copy the approved OpenCLIP file to `openclip\open_clip_pytorch_model.bin` under `$modelRoot`. Extract the three official OCR inference archives into the cache paths below, one complete model directory per name. Each path must point directly to the directory containing `inference.yml`. Keep the archives, hashes, and model files outside Git.

```powershell
$checkpoint = Join-Path $modelRoot 'openclip\open_clip_pytorch_model.bin'
$expectedHash = '1bd3c7172de5b207ceac554f5ab5266166f3b9baccc9af5989bc801016d080ad'
if ((Get-FileHash -LiteralPath $checkpoint -Algorithm SHA256).Hash -ne $expectedHash) {
    throw 'OpenCLIP checkpoint hash mismatch.'
}
$env:PADDLE_PDX_CACHE_HOME = Join-Path $ocrRoot 'paddlex-cache'
$ocrModels = Join-Path $env:PADDLE_PDX_CACHE_HOME 'official_models'
$env:VIEWSENSE_REAL_OCR_DET_DIR = Join-Path $ocrModels 'PP-OCRv5_mobile_det'
$env:VIEWSENSE_REAL_OCR_REC_DIR = Join-Path $ocrModels 'en_PP-OCRv5_mobile_rec'
foreach ($model in 'PP-OCRv5_mobile_det', 'en_PP-OCRv5_mobile_rec', 'PP-LCNet_x1_0_textline_ori') {
    $metadata = Join-Path (Join-Path $ocrModels $model) 'inference.yml'
    if (-not (Test-Path -LiteralPath $metadata -PathType Leaf)) { throw "Missing local metadata for $model" }
}
```

### Resume Task 20 with the exact offline smoke test

Disconnect network access for the run. `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK` skips upstream connectivity probes but does not prevent a download if the orientation cache is missing. All three assets must be in place first. The smoke test checks `EXIT` and a blank image.

```powershell
Set-Location (Join-Path $repo 'backend')
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = 'True'
& $ocrPython -B -m pytest -p no:cacheprovider -q -rs `
    tests/integration/test_vision_models_real.py::test_real_paddleocr_reads_a_rendered_sign
```

After a real pass, run a small CER baseline through the actual pipeline. This uses generated signs and checks that the `EXIT` result has text, confidence, and a normalized box in `FrameEvidence`. Save actual transcripts and the reported CER with the model versions. A later set of non-private sign photos can measure angle, glare, and blur. The plan specifies no numeric CER threshold.

```powershell
@'
import os
from datetime import datetime, timezone
from uuid import uuid4

from app.schemas.sessions import ConsentRecord
from app.services.vision.adapters import PaddleOcrEngine
from app.services.vision.decoder import PillowDecoder
from app.services.vision.pipeline import VisionPipeline
from tests.integration.test_vision_models_real import _sign

def edits(expected, actual):
    row = list(range(len(actual) + 1))
    for i, left in enumerate(expected, 1):
        next_row = [i]
        for j, right in enumerate(actual, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (left != right)))
        row = next_row
    return row[-1]

now = datetime.now(timezone.utc)
consent = ConsentRecord(policy_version="ocr-test", camera=True, recorded_at=now)
ocr = PaddleOcrEngine(language="en", det_model_dir=os.environ["VIEWSENSE_REAL_OCR_DET_DIR"],
                     rec_model_dir=os.environ["VIEWSENSE_REAL_OCR_REC_DIR"])
pipeline = VisionPipeline(ocr=ocr, decoder=PillowDecoder(), clock=lambda: now)
errors = characters = 0
for expected in ("EXIT", "STOP", "ROOM 204", "STAIRS", "PUSH"):
    result = pipeline.process_frame(session_id=uuid4(), consent=consent, session_active=True,
                                    captured_at=now, image_bytes=_sign(expected), declared_mime="image/png")
    evidence = result.evidence
    assert evidence is not None and evidence.provenance.ocr.status == "ok", result.issues
    actual = " ".join(" ".join(line.text for line in evidence.ocr_lines).upper().split())
    count = edits(expected, actual)
    errors += count
    characters += len(expected)
    print(f"{expected!r} -> {actual!r}: {count}/{len(expected)} edits")
    if expected == "EXIT":
        assert actual == "EXIT"
        for line in evidence.ocr_lines:
            box = line.bbox
            assert 0.5 <= line.confidence <= 1
            assert 0 <= box.x_min < box.x_max <= 1 and 0 <= box.y_min < box.y_max <= 1
print(f"Aggregate CER={errors / characters:.1%} ({errors}/{characters})")
'@ | & $ocrPython -B -
```

### PostgreSQL safety and exact regression nodes

Reuse the existing database only if you can verify the container, port binding, and disposable database. For a new computer, use the repository's Compose service with `pgvector/pgvector:pg16`, a unique ViewSense project and fresh volume. Publish `127.0.0.1:5433:5432` via a local Compose override that **replaces** the stock port list. The stock file binds all interfaces. The read-only init mount creates `viewsense_test` on the first start of an empty volume. Recheck that port 5433 is free before provisioning. [Compose override syntax](https://docs.docker.com/reference/compose-file/merge/#replace-value)

Protect all existing Docker volumes, including unrelated NeoBank resources. Avoid `docker compose down -v`, volume pruning, database resets, and broad pytest runs against any database you need to retain. The `pg_migrated` fixture can apply migrations and `pg_conn` can commit a table truncate. The exact nodes below connect to the already migrated disposable database and use `transaction(force_rollback=True)`. Run the whole module only if its other fixtures are separately approved for your disposable setup. [Fixture definitions](../backend/tests/integration/postgresql/conftest.py)

On a new machine, the following setup is for a **fresh, approved project only**. Skip it entirely if reusing a container or volume. It creates a new password for the new database only. Keep the shell open for the next steps.

```powershell
Set-Location $repo
$existingContainers = docker ps -a --filter 'name=^/viewsense-task22-postgres$' --format '{{.Names}}'
if ($LASTEXITCODE -ne 0 -or $existingContainers) { throw 'Docker unavailable or the target container already exists.' }
$existingVolumes = docker volume ls --filter 'name=viewsense-task22_viewsense_pgdata' --format '{{.Name}}'
if ($LASTEXITCODE -ne 0 -or $existingVolumes) { throw 'Docker unavailable or the target volume already exists.' }
if (Get-NetTCPConnection -LocalPort 5433 -State Listen -ErrorAction SilentlyContinue) { throw 'Port 5433 is in use.' }

$env:POSTGRES_USER = 'viewsense'
$env:POSTGRES_DB = 'viewsense_dev'
$env:POSTGRES_PASSWORD = [guid]::NewGuid().ToString('N')
$override = @'
services:
  postgres:
    container_name: viewsense-task22-postgres
    restart: "no"
    ports: !override
      - "127.0.0.1:5433:5432"
    healthcheck:
      test: ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "viewsense", "-d", "viewsense_test"]
'@
docker pull pgvector/pgvector:pg16
if ($LASTEXITCODE -ne 0) { throw 'pgvector image pull failed.' }
$override | docker compose -p viewsense-task22 --env-file database/.env.example `
    -f database/docker-compose.yml -f - up -d --pull never --wait postgres
if ($LASTEXITCODE -ne 0) { throw 'ViewSense database startup failed.' }
$visionTestUrl = "postgresql://viewsense:$($env:POSTGRES_PASSWORD)@127.0.0.1:5433/viewsense_test"
```

If reusing a database, set `$visionTestUrl` privately to its existing disposable database URL. Keep the URL out of command output and files. The checks below use the original container and project names. Adapt the checks if your dedicated project uses different names.

```powershell
Set-Location (Join-Path $repo 'backend')
if (-not $visionTestUrl) { throw 'Set $visionTestUrl privately in this shell.' }
$container = 'viewsense-task22-postgres'
$state = docker inspect --format '{{.State.Health.Status}} {{index .Config.Labels "com.docker.compose.project"}}' $container
if ($LASTEXITCODE -ne 0 -or $state -ne 'healthy viewsense-task22') { throw 'Wrong container or unhealthy.' }
$binding = docker port $container '5432/tcp'
if ($LASTEXITCODE -ne 0 -or ($binding -join ',') -ne '127.0.0.1:5433') { throw 'Unexpected port binding.' }
$serverId = docker exec $container psql -X -At -v ON_ERROR_STOP=1 -U viewsense -d viewsense_test -c 'SELECT system_identifier FROM pg_control_system();'
if ($LASTEXITCODE -ne 0 -or $serverId -notmatch '^\d+$') { throw 'Cannot verify the disposable server.' }
$env:TEST_DATABASE_URL = $visionTestUrl
$env:VIEWSENSE_EXPECTED_PG_SYSTEM_ID = $serverId
@'
import os
import psycopg
from psycopg.conninfo import conninfo_to_dict

try:
    url = os.environ["TEST_DATABASE_URL"]
    target = conninfo_to_dict(url)
    if tuple(target.get(k) for k in ("host", "port", "dbname")) != ("127.0.0.1", "5433", "viewsense_test"):
        raise SystemExit("Unexpected test database target.")
    if target.get("hostaddr", "127.0.0.1") != "127.0.0.1":
        raise SystemExit("Unexpected host address.")
    with psycopg.connect(url, connect_timeout=5, options="-c default_transaction_read_only=on") as db:
        identity = db.execute("SELECT current_database(), system_identifier::text FROM pg_control_system()").fetchone()
        if identity != ("viewsense_test", os.environ["VIEWSENSE_EXPECTED_PG_SYSTEM_ID"]):
            raise SystemExit("Connection does not match the ViewSense container.")
        print("Verified ViewSense test database on 127.0.0.1:5433")
except Exception as exc:
    raise SystemExit(f"Database precheck failed ({type(exc).__name__}).") from None
'@ | & $backendPython -B -
if ($LASTEXITCODE -ne 0) { throw 'Stop before migration or tests.' }
```

On a **fresh, confirmed disposable database only**, apply the existing migrations after approval. Skip the apply step when reusing the original migrated database. Confirm versions `0001`–`0005` with checksums, the `vector` extension, and `vector(512)` before running the tests.

```powershell
# Fresh disposable database only
& $backendPython -B -m app.db.migrate --dry-run
if ($LASTEXITCODE -ne 0) { throw 'Migration dry-run failed.' }
$priorDatabaseUrl = $env:DATABASE_URL
try {
    $env:DATABASE_URL = $env:TEST_DATABASE_URL
    $migrationOutput = & $backendPython -B -m app.db.migrate --apply 2>&1
    if ($LASTEXITCODE -ne 0) { throw 'Migration apply failed. Stop and inspect locally.' }
    $migrationOutput
} finally {
    $env:DATABASE_URL = $priorDatabaseUrl
}

# Read-only schema checks for either a fresh or existing database
docker exec $container psql -X -v ON_ERROR_STOP=1 -U viewsense -d viewsense_test `
    -c 'SELECT version, checksum FROM public.schema_migrations ORDER BY version;' `
    -c "SELECT extversion FROM pg_extension WHERE extname = 'vector';" `
    -c "SELECT format_type(atttypid, atttypmod) FROM pg_attribute WHERE attrelid = 'public.visual_observations'::regclass AND attname = 'clip_embedding' AND NOT attisdropped;"
```

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:VIEWSENSE_REAL_OPENCLIP_CHECKPOINT = $checkpoint
$testFile = 'tests/integration/postgresql/test_embedding_persistence.py'
& $backendPython -B -m pytest -p no:cacheprovider -q -rs --tb=no `
    "${testFile}::test_real_openclip_checkpoint_produces_stored_vector" `
    "${testFile}::test_real_openclip_ranks_multiple_images_within_session" `
    "${testFile}::test_real_historical_question_uses_eligible_frame"
```

For local tests without any database connection, use a fresh ignored pytest temp path. This avoids Windows permission errors in the default temp directory:

```powershell
Set-Location (Join-Path $repo 'backend')
Remove-Item Env:TEST_DATABASE_URL -ErrorAction SilentlyContinue
$pytestTemp = Join-Path (Resolve-Path .venv) ('pytest-handover-' + [guid]::NewGuid().ToString('N'))
& $backendPython -B -m pytest -p no:cacheprovider --basetemp $pytestTemp -q -rs `
    tests/test_vision_providers_fake_runtime.py tests/test_vision_runtime.py tests/test_vision_pipeline.py `
    tests/test_embedding_near_duplicate.py tests/test_grounding_semantic_citations.py `
    tests/test_workflow_memory_qa.py tests/test_visual_memory.py
```

## Recommended next steps

1. **Finish Task 20.** Run the post-fix real OCR smoke node offline, then verify `FrameEvidence` and record actual CER. If it fails, keep the exact error and check the loaded model names, orientation cache, and CPU runtime before changing dependencies or the adapter. Real English OCR is still unverified.
2. **Implement T06 and close the remaining Task 59 gap.** The [test plan](architecture/testing-and-demo-plan.md#1-test-categories) expects text query `sign` to return a frame with `EXIT` through pgvector. The current provider embeds images and `QuestionService` searches from a recent image anchor. The OCR substring filter is a separate search. Add local text encoding to the existing OpenCLIP provider using the same checkpoint, then add one rollback-only test with an EXIT fixture and unrelated images. Verify the returned frame ID without adding a public endpoint or schema change. Use the [OpenCLIP provider](../backend/app/services/vision/embeddings/openclip.py) and [persistence integration tests](../backend/tests/integration/postgresql/test_embedding_persistence.py).
3. **Move toward the MVP.** Verify the real OCR output through the consent-gated development upload and a cited answer for Task 36. Verify YOLO under Task 19 after the checkpoint and license decision. Calibrate Task 41 with real image pairs. Keep Arabic OCR, learned VLM, and the live camera-to-worker path as separate verification steps.

No runtime tests, installs, database changes, or model downloads were performed while writing this handover. The results above come from recorded runs during development.
