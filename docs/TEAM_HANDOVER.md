# Team handover — ViewSense / Multimedia AI Assistant

| Field | Value |
|-------|--------|
| **Document date** | 2026-11-11 |
| **Git branch** | `feature/continue-real-ai-integration` (tracking `origin/feature/continue-real-ai-integration`) |
| **Last commit on branch** | `3880566` — `test: prevent PostgreSQL checksum drift between test runs` |
| **Working tree at handover authoring** | **33 modified + 36 untracked** source/doc files (pre-commit review). |
| **Authoritative task plan** | `docs/architecture/development-implementation-plan.md` (v0.3.0, tasks **1–74**) |
| **Status evidence** | `PROJECT_STATUS.md`, `docs/implementation-audit.md` |

---

## 1. Project overview

**ViewSense** (Multimedia AI Assistant) helps blind and low-vision users ask questions about what the camera sees, with grounded answers, evidence references, and (planned) voice and live streaming.

**Target architecture**

- **Mobile (primary):** Flutter — `frontend/mobile_flutter/`
- **Dashboard:** React + Vite + TypeScript — `frontend/dashboard/`
- **Backend:** FastAPI (Python) — `backend/`
- **Database:** PostgreSQL + pgvector (optional dev/test harness) — `database/`
- **Realtime:** Self-hosted LiveKit on LAN (planned; not verified end-to-end)
- **AI:** Local/free stack only (OpenCLIP, YOLO, OCR, SmolVLM, faster-whisper, Piper) — **most real inference NOT VERIFIED**

**Legacy:** `frontend/mobile/` (React Native/Expo) is preserved but not the implementation target (`PROJECT_STATUS.md` §1).

**Privacy:** No face recognition; no “safe to navigate” claims; raw frames are not persisted in PostgreSQL (`storage_ref` must be `None`). Ephemeral RGB previews exist only in RAM for `VLM_PROVIDER=local_smol`.

---

## 2. Technologies and services

| Layer | Stack |
|-------|--------|
| API | FastAPI, Pydantic v2, uvicorn, httpx |
| Auth | Session bearer credentials, consent records, viewer grants |
| Vision | Pillow, numpy; optional onnxruntime, paddleocr, open-clip-torch, torch (CPU) |
| VLM | `mock` (default), `grounded`, `local_llm`, `local_smol` (offline Transformers — **not verified**) |
| DB | psycopg3, migrations `0001`–`0005` (pgvector in `0005`) |
| LiveKit | `livekit-api` JWT minting; Flutter/React **scaffolds only** |
| Mobile | Flutter (Dart) |
| Dashboard | React 18, TypeScript, Vite |

---

## 3. Repository structure (important paths)

```
multimedia-ai-assistant/
  AGENTS.md                 # Contributor rules
  .env.example              # Template env (no secrets)
  PROJECT_STATUS.md         # Evidence-based status (sections §24–§27 most recent)
  backend/
    app/                    # FastAPI application
    tests/                  # Unit + integration tests
    requirements.txt
  database/
    migrations/             # 0001–0005 SQL
    docker-compose.yml      # pgvector/pgvector:pg16
  docs/
    architecture/           # Official 74-task plan v0.3.0
    implementation-audit.md
    smolvlm-model-setup.md
    openclip-checkpoint-approval.md
    frame-ingestion-contract.md
  frontend/
    mobile_flutter/         # Target mobile app
    mobile/                 # Legacy Expo (preserve)
    dashboard/              # React dashboard
  livekit/                  # Compose example + README (untracked scaffold)
```

**High-impact backend modules (recent work, often uncommitted)**

| Area | Path |
|------|------|
| Session registry (PostgreSQL) | `backend/app/services/sessions/postgres_registry.py` |
| Visual memory (PostgreSQL) | `backend/app/services/memory/visual_memory.py`, `factory.py` |
| OpenCLIP embeddings | `backend/app/services/vision/embeddings/` |
| Frame ingestion + dedup | `backend/app/services/vision/ingestion.py`, `pipeline.py` |
| SmolVLM | `backend/app/services/vlm/smol_vlm_provider.py`, `smol_vlm_runtime.py`, `frame_image_cache.py` |
| HTTP E2E (PG) | `backend/tests/integration/postgresql/test_e2e_semantic_qa_http.py` |

---

## 4. Setup instructions

### 4.1 Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy ..\.env.example ..\.env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers
```

- Health: `http://127.0.0.1:8000/api/v1/health`
- OpenAPI: `http://127.0.0.1:8000/docs`
- Details: `backend/README.md`, `docs/session-auth-contract.md`

**Defaults:** in-memory session registry and in-memory visual memory. PostgreSQL backends are **opt-in** (`development`/`test` only for registry until team-approved).

### 4.2 Database (optional, for integration tests / PG features)

```powershell
cd database
copy .env.example .env
docker compose up -d
```

Requires **pgvector image** (`pgvector/pgvector:pg16`). See `database/README.md`.

```powershell
cd backend
$env:DATABASE_URL="postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_dev"
python -m app.db.migrate --apply
```

### 4.3 Flutter mobile

```powershell
cd frontend\mobile_flutter
flutter pub get
flutter test
flutter run
```

See `frontend/mobile_flutter/README.md`. LiveKit publishing is **not** fully implemented.

### 4.4 React dashboard

```powershell
cd frontend\dashboard
npm install
npm run build
npm run dev
```

See `frontend/dashboard/README.md`.

---

## 5. Environment variables (no secrets)

Copy from `.env.example`. Key groups:

| Variable | Purpose |
|----------|---------|
| `APP_ENV` | `development` / `test` / `production` — gates dangerous backends |
| `SESSION_AUTH_MODE` | `enforced` (default) or `legacy` (dev only) |
| `SESSION_REGISTRY_BACKEND` | `memory` (default) or `postgres` (+ `DATABASE_URL`) |
| `VISUAL_MEMORY_BACKEND` | `memory` (default) or `postgres` — **requires** `SESSION_REGISTRY_BACKEND=postgres` |
| `DATABASE_URL` / `TEST_DATABASE_URL` | PostgreSQL harness |
| `VLM_PROVIDER` | `mock` (default), `grounded`, `local_llm`, `local_smol` |
| `SMOL_VLM_MODEL_PATH` | Local HF snapshot directory (**no weights in repo**) |
| `EMBEDDING_PROVIDER` / `EMBEDDING_MODEL_PATH` | OpenCLIP local checkpoint |
| `VISION_DETECTOR` / `VISION_OCR` | Real vision providers when configured |
| `LIVEKIT_*` | Token minting; streaming off unless `MEDIA_STREAMING_ENABLED=true` |
| `FRAME_INGESTION_ENABLED` | Dev/test frame POST route |
| `VIEWSENSE_REAL_SMOL_VLM` | Opt-in flag for real SmolVLM pytest |
| `VIEWSENSE_REAL_OPENCLIP_CHECKPOINT` | Opt-in flag for real OpenCLIP PG test |

Never commit `.env`, real API secrets, or model files.

---

## 6. Running tests

```powershell
cd backend
.\.venv\Scripts\Activate.ps1

# Default (most PostgreSQL tests skipped)
pytest -q

# Full PostgreSQL + contract parametrization
$env:TEST_DATABASE_URL="postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_test"
pytest -q

# PostgreSQL integration only
pytest tests/integration/postgresql -q

# Opt-in real SmolVLM (weights + transformers required; not run in CI by default)
$env:VIEWSENSE_REAL_SMOL_VLM="1"
$env:SMOL_VLM_MODEL_PATH="C:\viewsense-models\smolvlm-256m-instruct"
$env:HF_HUB_OFFLINE="1"
pytest tests/integration/test_smol_vlm_real.py -q
```

**Last recorded results (2026-11-11, developer machine, `backend\.venv`, Python 3.11.5)**

| Suite | Command context | Result |
|-------|-------------------|--------|
| Full backend | `pytest -q` + `TEST_DATABASE_URL` | **798 passed, 19 skipped**, 2 warnings (~88s) |
| Full backend | `pytest -q` without `TEST_DATABASE_URL` | **757 passed, 34 skipped**, 1 warning (~85s) |
| PostgreSQL dir | `pytest tests/integration/postgresql -q` | **19 passed, 1 skipped** |
| Session contract | `test_session_registry_contract.py` + PG | **44 passed** (memory + postgres) |

Skips include: real OpenCLIP checkpoint, real SmolVLM, missing `transformers`, LiveKit Docker integration, etc.

**Environment at handover:** `torch 2.15.0+cpu` present; **`transformers` not installed**; **no model weights downloaded**.

---

## 7. Implemented vs tested vs real AI inference

| Kind | Meaning |
|------|---------|
| **Implemented (code)** | Classes, routes, factories exist in the worktree |
| **Tested** | Automated pytest passes (may use fakes/mocks) |
| **Real inference verified** | Opt-in test or manual run with actual weights on device |

Do **not** treat mock VLM/vision tests as proof of real AI quality.

---

## 8. Official tasks 1–74 (numbering preserved)

Legend: **Plan** = tag in `development-implementation-plan.md`. **Current** = evidence on branch + uncommitted work (2026-11-11). Tasks not listed as upgraded remain at plan baseline unless noted in `implementation-audit.md`.

| # | Task (short) | Plan | Current evidence |
|---|----------------|------|------------------|
| 1 | Workshop / contract / API auth | Partial | Session auth enforced in API; contract still draft in places |
| 2 | Free-stack architecture docs | Completed | `docs/architecture/*` |
| 3 | Repo layout | Partial | Backend + Flutter + dashboard present |
| 4 | PostgreSQL + pgvector | Pending | **PARTIAL** — migrations, docker, `0005` pgvector; harness tests |
| 5 | FastAPI foundation | Completed | VERIFIED in tests |
| 6 | Pydantic schemas | Completed | VERIFIED |
| 7 | In-memory session store | Completed | VERIFIED |
| 8 | VLM interface + mock | Completed | VERIFIED |
| 9 | Mock vision | Completed | VERIFIED |
| 10 | Questions/frames/history APIs | Completed (auth gap in plan) | **Partial+** — session auth added |
| 11 | LiveKit JWT endpoint | Completed (partial grants) | **Partial** — operator grants in progress (uncommitted) |
| 12 | Flutter bootstrap | Pending | **Partial** — shell + tests |
| 13 | Dashboard bootstrap | Pending | **Partial** — build passes |
| 14 | Self-hosted LiveKit LAN | Pending | **Partial** — `livekit/` example; **NOT VERIFIED** streaming |
| 15 | Privacy baseline | Partial | Consent in API; retention partial |
| 16 | Week 1 gate | Partial | — |
| 17 | OpenCV preprocessing | Pending | **Partial** — Pillow pipeline, quality metrics |
| 18 | Quality + dedup | Pending | **Partial** — hash + embedding near-dup |
| 19 | YOLO integration | Pending | Code/adapters; **NOT VERIFIED** real weights |
| 20 | PaddleOCR EN | Pending | Adapter; **NOT VERIFIED** |
| 21 | PaddleOCR AR | Pending | NOT STARTED / NOT VERIFIED |
| 22 | OpenCLIP embeddings | Pending | **PARTIAL** — provider + PG persist; **checkpoint NOT VERIFIED** |
| 23 | `process_frame()` unified | Pending | **Partial** — `VisionPipeline` |
| 24 | Frame metadata persistence | Pending | **PARTIAL** — PG visual memory opt-in |
| 25 | Postgres session store adapter | Pending | **PARTIAL** — `PostgresSessionRegistry` (not full `SessionStore` swap) |
| 26 | Internal frame ingest | Pending | Owner frame route when `FRAME_INGESTION_ENABLED` |
| 27 | LiveKit frame consumer | Pending | NOT STARTED |
| 28 | LiveKit operator grants | Partial | **Partial** — code/tests in worktree |
| 29–30 | Flutter publisher / dashboard subscriber | Pending | Scaffolds only |
| 31–32 | Flutter HTTP / dashboard panels | Pending | Partial client code |
| 33–35 | STT / TTS / mobile voice | Pending | Speech ports; **NOT VERIFIED** |
| 36 | Questions + real vision | Partial | Pipeline can feed store; default mock VLM |
| 37–39 | Data messages / scheduler / W2 gate | Pending | — |
| 40 | Semantic retrieval | Pending | **PARTIAL** — pgvector search + HTTP E2E |
| 41 | Image similarity in pipeline | Pending | **PARTIAL** — near-duplicate threshold |
| 42 | SmolVLM-256M provider | Pending | **PARTIAL** — runtime + tests; **real inference NOT VERIFIED** |
| 43–45 | Moondream / LAN VLM / RAM orchestration | Pending | NOT STARTED |
| 46 | NLP routing | Partial | Grounding intents |
| 47 | Arabic voice path | Pending | NOT STARTED |
| 48 | Production VLM path | Partial | Grounded/local_smol honest uncertainty |
| 49 | Analysis consolidation | Pending | Partial evidence refs |
| 50–55 | UI / W3 gate | Pending | — |
| 56 | Integration test expansion | Partial | Large pytest suite; markers partial |
| 57–60 | Vision/speech/LiveKit tests | Pending | — |
| 61 | Session isolation tests | Partial | Auth + PG E2E |
| 62–63 | Network / profiling | Pending | — |
| 64 | VLM evaluation report | Pending | Approval docs only |
| 65 | Failure modes | Partial | High uncertainty paths |
| 66 | Retention / deletion | Partial | Registry purge; media not stored |
| 67 | JWT / API hardening | Partial | Session tokens; ingest auth pending |
| 68–70 | Demo / docs / W4 | Pending | — |
| 71–74 | STAR optional graph | Pending (optional) | NOT STARTED |

**Core MVP:** majority **Partial** or **Pending**. No task should be marked **VERIFIED COMPLETE** for real AI without opt-in inference proof.

---

## 9. AI integration status

| Component | Code | Automated tests | Real inference |
|-----------|------|-----------------|----------------|
| **OpenCLIP** | `vision/embeddings/openclip.py` | Unit + PG (fake/test embedder in E2E) | **NOT VERIFIED** — no checkpoint in repo; opt-in test skipped |
| **SmolVLM** | `smol_vlm_provider.py`, `smol_vlm_runtime.py` | Unit + opt-in integration | **NOT VERIFIED** — **no weights downloaded**; `transformers` not installed |
| **YOLO** | `onnx_yolo.py`, adapters | Refusal/fake runtime tests | **NOT VERIFIED** |
| **OCR** | Paddle adapters | Fake/refusal tests | **NOT VERIFIED** |
| **VLM mock/grounded** | `mock_provider.py`, `grounded_provider.py` | Extensive | Deterministic only (not real AI) |
| **local_llm** | `local_llm_provider.py` | HTTP mock transport | **NOT VERIFIED** on device |
| **Speech STT/TTS** | `services/speech/*` | Fakes | **NOT VERIFIED** |

### SmolVLM — follow-ups not done

1. **Real checkpoint verification** — follow `docs/smolvlm-model-setup.md` (manual download + `VIEWSENSE_REAL_SMOL_VLM=1`).
2. **Compatibility prompt alignment** — official HF recipe uses `apply_chat_template` with message roles; **this repository still uses a flat text prompt**. A planned “SmolVLM compatibility” prompt/chat-template change has **not been applied** (quality risk).
3. **`transformers>=4.48`** not installed in `.venv` yet.

### OpenCLIP — follow-ups not done

Follow `docs/openclip-checkpoint-approval.md`. Set `EMBEDDING_MODEL_PATH` and run `test_real_openclip_checkpoint_produces_stored_vector` (skipped without checkpoint).

---

## 10. LiveKit status

| Item | Status |
|------|--------|
| JWT token API | Implemented + unit tests |
| Operator / data grants | Partial (uncommitted) |
| Docker server | Example in `livekit/` — **do not assume pulled/running** |
| Flutter publisher | Scaffold (`livekit_session_scaffold.dart`) — **NOT VERIFIED** |
| React/RN scaffold | `livekitSession.ts` — **NOT VERIFIED** |
| Frame bridge (stream → ingestion) | **NOT STARTED** |
| Physical device demo | **NOT VERIFIED** |

---

## 11. Database migrations

| Migration | Purpose |
|-----------|---------|
| `0001` | `assistant_sessions`, credentials, consent, audit |
| `0002`–`0004` | Visual observations, retention (no raw media) |
| `0005` | `clip_embedding vector(512)` — requires **pgvector** |

Apply with `python -m app.db.migrate --apply`. Integration tests use `TEST_DATABASE_URL` and session-scoped truncate.

**Coherence rule:** `VISUAL_MEMORY_BACKEND=postgres` requires `SESSION_REGISTRY_BACKEND=postgres`.

---

## 12. Known issues and limitations

- **8 GB RAM / CPU-only laptop** — sequential inference (task 45) not implemented; loading OpenCLIP + SmolVLM + YOLO together risks OOM.
- **Unified university Word document** still missing from `docs/reference/`.
- **`AGENTS.md`** still mentions React Native; **`PROJECT_STATUS.md`** says Flutter is canonical.
- **Large uncommitted diff** on `feature/continue-real-ai-integration` — teammate must review before commit.
- **PostgreSQL session registry** — dev/test only; default remains `memory`.
- **SmolVLM opt-in test** does not assert color-specific answers (only non-empty output).

---

## 13. Recommended next steps (priority order)

1. **Review uncommitted changes** with the product owner; agree commit split (session/PG, embeddings, SmolVLM, LiveKit scaffolds).
2. **Approve and place model weights** outside repo:
   - OpenCLIP ViT-B-32 → verify task **22**.
   - SmolVLM HF snapshot → `pip install transformers` → verify task **42** opt-in test.
3. **Apply SmolVLM chat-template compatibility** (align with HuggingFaceTB inference recipe) — **not done yet**.
4. **LiveKit:** deploy server on LAN (with approval), implement Flutter publisher + dashboard subscriber, then frame-ingestion bridge (task **27**).
5. **YOLO/OCR weights** per `docs/vision-model-setup.md` after license approval (task **19–21**).
6. **Speech loop** on Flutter after STT/TTS model approval (tasks **33–35**).
7. Run full pytest with and without `TEST_DATABASE_URL` after any merge; update `PROJECT_STATUS.md` § with dated counts.

---

## 14. Files that must NOT be committed

- `.env`, `database/.env`, any `*.env.local` with real secrets
- `backend/.venv/`, `node_modules/`, `__pycache__/`, `.pytest_cache/`
- Model weights: `*.safetensors`, `*.pt`, `*.onnx`, `*.bin`, `C:\viewsense-models\**`
- Camera recordings, private images, local recordings
- Database data volumes (Docker bind mounts with user data)
- LiveKit production API secrets

`.gitignore` already lists many patterns (`*.safetensors`, etc.) — verify before `git add`.

---

## 15. Suggested commit groups (for owner review — not executed)

**Candidate include (after review):**

- Backend: session registry, visual memory, embeddings, ingestion, SmolVLM, grounding, config, tests
- Database: `0005_pgvector_embeddings.sql`, `docker-compose.yml`, `README.md`
- Docs: `implementation-audit.md`, `smolvlm-model-setup.md`, `openclip-checkpoint-approval.md`, `local-vlm-approval.md`, `TEAM_HANDOVER.md`
- LiveKit scaffolds + `livekit/README.md`
- `.env.example`, `PROJECT_STATUS.md` (dated test evidence)

**Exclude / never stage:**

- `.env`, credentials, weights, `.venv`, caches
- Accidental `pyc` or test artifact dumps under `backend/.pytest_cache/`

---

## 16. Risky changes needing review before commit

| Risk | Detail |
|------|--------|
| **Postgres defaults** | Code refuses `SESSION_REGISTRY_BACKEND=postgres` in production `APP_ENV`; confirm product intent before widening. |
| **FK coercion** | Forcing registry+visual memory pairing may break misconfigured deployments — intentional but document ops. |
| **Ephemeral VLM RGB** | RAM-only previews at ingest — confirm privacy/DPIA alignment. |
| **LiveKit token grants** | Operator role changes affect dashboard security model. |
| **Breaking test count** | 798 vs 757 depending on `TEST_DATABASE_URL` — CI must set env consistently. |
| **SmolVLM without chat template** | May produce weak/instruct-noncompliant answers until compatibility work lands. |

---

## 17. References

- `AGENTS.md` — contributor rules  
- `docs/architecture/development-implementation-plan.md` — tasks 1–74  
- `docs/implementation-audit.md` — audit snapshots §10–§13  
- `PROJECT_STATUS.md` — §26–§27 latest metrics  
- `docs/smolvlm-model-setup.md`, `docs/openclip-checkpoint-approval.md`  
- `docs/session-auth-contract.md`, `docs/frame-ingestion-contract.md`

---

*Handover document; keep updated when integration test counts or branch pointers change.*
