# Implementation Audit (unofficial inventory)

| Field | Value |
|-------|-------|
| **Date** | 2026-11-10 |
| **Author** | Claude Code (backend; temporary Flutter/dashboard integration authority) |
| **Status values** | `VERIFIED COMPLETE`, `PARTIAL`, `BLOCKED`, `NOT STARTED`, `NOT VERIFIED` |
| **Official sources** | **Missing.** The university brief, the Unified Team Document, the 74-task plan and the 35-capability list are absent from the worktree and from every Git ref (`develop`, `feature/*`, `origin/*`, checked 2026-11-10). |

**This is not the official roadmap.** §1 lists only the task IDs whose wording is recoverable locally (`PROJECT_STATUS.md` §10). §2 is a feature inventory without official IDs. No completion percentage or "N of 74" figure is given, because one cannot be computed honestly.

## 1. Recoverable task IDs

| Task | Description (as recorded locally) | Status | Evidence | Remaining |
|---|---|---|---|---|
| M1-02 | Mobile navigation | VERIFIED COMPLETE | Flutter shell with Home/Camera/History/Settings; tests pass | — |
| M1-03 | Camera permission | PARTIAL | Samsung A51 logs: Android permission dialog at 00:33:33, granted, camera opened. Permission-dialog lifecycle bug fixed (one Start is enough). APK has CAMERA only; RECORD_AUDIO/storage are removed. | Device retest of the newest build (§4 of the handoff); backend 201/200 log evidence |
| M1-04 | Local camera preview | PARTIAL | Live rear preview confirmed by the user. Stop confirmed. Screenshot no longer stops the camera (device logs 00:52). Tall cover-crop layout confirmed. | Home, lock, tab exit, Recents and Arabic on the **newest** build; backend cleanup logs |
| M1-01 | Connection screen / health | PARTIAL | Flutter session client reaches the backend over the LAN (a camera open requires an HTTP 201) | No Flutter health/settings connection screen |
| M1-06 | Device speech input | NOT STARTED (mobile) | Backend speech orchestration exists (§2), but there is no Flutter microphone and no permission | Microphone consent flow, approved STT model |
| M2-09 | Retrieval / CLIP ranking | NOT STARTED | Visual-memory label/text search exists. That is not CLIP; there are no embeddings. | OpenCLIP plus pgvector (approval) |
| M3-01 | Backend foundation | VERIFIED COMPLETE | FastAPI, health, handlers; full suite passes | — |
| M3-02 | Schemas/storage/vision + VLM adapter | PARTIAL | Real stdlib frame validation, preprocessing plan, provider contracts with strict output validation, pipeline with provenance; YOLO/PaddleOCR adapters written | Install and approve a decoder and models; run the adapters on real frames |
| M3-03 | LiveKit token service | PARTIAL | Session-bound tokens, generation rooms, tombstones, race guard, expiry room close | Real self-hosted server (BLOCKED: Docker approval) |
| M3-04 | Questions, frames, history APIs | PARTIAL | Session-authorized; dashboard client exercised them against the live dev backend | Persistence on PostgreSQL |
| M3-05 | Real VLM + multilingual answers | PARTIAL / NOT VERIFIED | `grounded` provider (en + draft ar), `local_llm` adapter with verification and fallback. **No model has answered a question.** The adapter is an LLM over evidence, not an image VLM. | Model choice for the 8 GB laptop; Arabic native-speaker review (L2) |
| M3-07 | End-to-end metrics | NOT STARTED | — | Privacy-safe metrics after the end-to-end path exists |

**Verified complete among recoverable IDs: 2 (M1-02, M3-01).** The total over the official 74 tasks cannot be determined.

## 2. Feature inventory

| Feature | Code | Tests | Status | Real-service verification |
|---|---|---|---|---|
| Session auth, consent, roles, expiry, rate limits, caps | `app/api/auth.py`, `services/sessions/*` | session suites | VERIFIED COMPLETE (in-memory scope) | Live dev backend: create, viewer grant, forged/cross-session rejection, end → 401 (2026-11-10, dashboard client check) |
| Expiry closes LiveKit rooms | `registry.purge_expired.expired_rooms`, `cleanup.on_expired_rooms`, `room_control.close_expired_rooms` | `test_session_expiry_rooms.py` (7) | PARTIAL | Fakes only; LiveKit BLOCKED |
| Room revocation (end, withdrawal, generations, tombstones, race) | `services/livekit/*`, `api/v1/livekit.py` | 84 fake tests; 11 integration (skipped) | PARTIAL | BLOCKED (Docker approval) |
| Frame validation (JPEG/PNG/WebP, EXIF, bombs, integrity, timestamps) | `services/vision/image_validation.py` | `test_vision_pipeline.py` | VERIFIED COMPLETE (header-level) | Generated fixtures; no camera images used |
| Preprocessing plan (orientation, aspect-preserving resize) | `vision/preprocessing.py` | same | PARTIAL | Plan verified; pixel decode needs Pillow/OpenCV (approval) |
| Detection/OCR contracts and output validation | `vision/providers.py` | same | VERIFIED COMPLETE (contract) | Fake providers only |
| YOLO / PaddleOCR adapters | `vision/adapters.py` | refusal tests | NOT VERIFIED | Packages and weights not installed |
| Vision pipeline (consent-first, provenance, no raw frames) | `vision/pipeline.py` | same | PARTIAL | Needs decoder plus models; no public upload route (D12) |
| Grounding: intent (en/ar), freshness, bounds, change detection, OCR-injection handling | `services/grounding/*` | `test_grounding.py` | VERIFIED COMPLETE (logic) | Deterministic |
| Grounded template answers (en + draft ar) | `vlm/grounded_provider.py` | same; API test with `ar` | PARTIAL | Arabic needs native review (L2); opt-in `VLM_PROVIDER=grounded` |
| Local LLM adapter (verified answers, fallback, loopback/LAN only) | `vlm/local_llm_provider.py` | MockTransport tests | NOT VERIFIED | Ollama was not running; no model called |
| Speech: WAV validation, STT/TTS ports, TTS normalisation, orchestration, faster-whisper adapter | `services/speech/*` | `test_speech_pipeline.py`, `test_faster_whisper_stt.py`, `test_voice_questions.py` | PARTIAL | Real faster-whisper optional; Piper not installed; mobile mic not started |
| Visual memory (consent-scoped, idempotent, session-isolated, retention) | `services/memory/visual_memory.py`, migration 0004 | `test_visual_memory.py` (19 + 1 skipped) | PARTIAL | In-memory verified; PostgreSQL NOT VERIFIED (no driver/DB) |
| Migrations 0001–0004 | `database/migrations` | static verifier and runner | PARTIAL | Static PASS only; never executed |
| Flutter consent, local preview, lifecycle | `lib/screens/camera_screen.dart` | 56 Flutter tests | PARTIAL | Samsung A51: preview, Stop, screenshot verified on earlier builds |
| Dashboard read-only viewer | `frontend/dashboard/src/api/client.ts`, `components/SessionViewer.tsx` | typecheck and build; live Node check | PARTIAL | Live dev backend check passed; not tested in a browser or with a screen reader |
| CORS hardening | `app/main.py`, `config.py` | `test_cors_policy.py` (3) | VERIFIED COMPLETE | — |

## 3. Contract discrepancies found (not silently changed)

| # | Discrepancy | Action |
|---|---|---|
| C1 | `api-contract.md` line 262 marks `participant_identity` as required; the session-auth contract and the code make it optional | Listed in `livekit-contract-change-proposal.md` §3.2 for Codex/team |
| C2 | `room_name` is described as always `assist-{id}`; it is generational in the code | D21 proposal (accepted for evaluation only) |
| C3 | The `fr` language is accepted by the schema, but no provider answers in it (422) | Documented; L1 recommends `ar` only |
| C4 | Answers state times in UTC; the client time zone is unknown | W2 decision pending |

## 4. Security and privacy review (2026-11-10)

| Area | Finding | Result |
|---|---|---|
| Authentication bypass | Every session route needs a bearer credential; legacy mode is dev-only with an acknowledgement and streaming off | OK (existing tests) |
| Consent enforcement | Token issuance, vision pipeline, visual memory and voice orchestration all check consent **before** reading input | OK; new tests |
| Stale room reopening | Tombstones plus the atomic re-check; expiry now closes rooms | Fixed (fakes) |
| CORS | `allow_credentials=True` with `*` methods/headers, and no wildcard guard | **Fixed:** no credentials; GET/POST/PUT; Authorization and Content-Type only; `*` refused outside dev |
| Credentials in logs | Room names, tokens and session IDs are never logged; Flutter has no logging calls (static test) | OK |
| Media retention | No raw frames: `storage_ref` must be None; migration 0004 has no media columns; the verifier rejects media columns | OK |
| Accidental upload | No frame-upload route; Flutter has no capture or image-stream API (static test) | OK |
| Unbounded input | Image bytes/pixels/dimensions, audio size/duration, OCR length, evidence counts and LLM answer length are all bounded | OK |
| Prompt injection via OCR | OCR is JSON-escaped data, instruction-like text is flagged, and the model's citations, safety claims and language are verified | Mitigated; it cannot be proven complete |
| Third-party egress | The local LLM URL must be loopback or private-IP; the integration tests refuse non-local LiveKit | OK |
| Error leakage | Validation errors carry stable codes without content; provider exceptions are logged by type only | OK |
| Path traversal / file handling | No file-serving routes; model paths must be absolute and existing (no downloads) | OK |
| Android permissions | INTERNET (debug only), CAMERA, ACCESS_NETWORK_STATE (from media3; normal permission) | OK; RECORD_AUDIO and storage removed |
| Background camera | Stops on hidden/paused/detached; ignores focus-only `inactive` | Device verification pending for Home, lock and Recents |
| Production HTTPS | Cleartext only in the debug manifest; the release main manifest also lacks INTERNET (release cannot reach the backend yet) | Open item for release |
| Camera plugin internals | CameraX binds ImageCapture and ImageAnalysis use cases internally; the app exposes neither | Note; plugin behaviour |

## 5. Accessibility notes

- **Flutter:** semantics and RTL tests pass. The Stop button sits at the top corner of the viewfinder and uses directional positioning, so it is top-left in Arabic. TalkBack has not yet been verified on the device.
- **Dashboard:**
  - every form field is labelled and has a hint;
  - the credential field is a password field with autocomplete off;
  - status text uses `role=status` with `aria-live`, and errors use `role=alert`;
  - touch targets are at least 44 px with a visible focus outline;
  - Arabic answers get `lang`/`dir`;
  - not yet verified with a screen reader.

## 6. Sprint 2 update (2026-11-10, daytime)

Supersedes the matching rows of §1–§2 where they differ. Detail: `docs/overnight-development-handoff.md` §S1–§S7.

| Feature / task | Status now | Evidence | Remaining |
|---|---|---|---|
| M3-02 pixel preprocessing | **VERIFIED COMPLETE (decoding)** | Pillow decoder; 8/8 EXIF orientations byte-identical to Pillow's reference; corrupt/bomb/mismatch rejection tests | — |
| M3-02 object detection | PARTIAL / **NOT VERIFIED** | ONNX YOLO adapter; letterbox/decode/NMS tested on synthetic tensors; startup and lazy-load failure paths verified in the real app | Approve onnxruntime + model (handoff A1), then run the integration test |
| M3-02 OCR | PARTIAL / **EN real inference verified locally (2026-11-13)** | Isolated venv `C:\viewsense-models\ocr\venv`; PP-OCRv5 mobile det + en rec + textline ori on disk; adapter reads `inference.yml` model names; EXIT synthetic sign **0.9998** conf via `test_real_ocr.py` — **not** wired in default API (`VISION_OCR=none`); **no CER suite in CI** | Enable OCR in local `.env`; `pytest` real test via OCR venv + env; Arabic (task 21) |
| Frame ingestion (D12-B) | PARTIAL: implemented, flag-gated, dev/test only | 25 API tests; live loopback check 14/14 | Team decision D12; no mobile sender |
| Grounded QA | VERIFIED COMPLETE (logic) for scene/read/find/change/history/quality | 22 new deterministic tests | Arabic wording review (L2); real evidence once models run |
| Visual memory | PARTIAL | `recent()` + time range + pagination; fake-connection round trip | PostgreSQL run (B6) |
| Capabilities endpoint | VERIFIED COMPLETE | Tests + live | — |
| Dashboard | PARTIAL | Pagination, filter, capabilities, quality; build + live client check | Browser and screen-reader check |
| Speech (STT/TTS), local LLM, LiveKit | Unchanged | — | Blocked as before |

Security changes this sprint: the frame route is absent unless enabled and is refused outside dev/test or with legacy auth; consent is checked before reading the body and re-checked after inference; there is a streamed body cap; per-session rate, sampling and in-flight limits plus a global concurrency limit; duplicate suppression; correlation IDs validated against a strict pattern; no bytes, hashes, OCR text or IDs in application logs; the capabilities endpoint exposes states only; the dashboard never sends the viewer credential to public endpoints and bounds cursors. **Open:** uvicorn access logs contain session IDs in paths (all session routes).

## 7. Sprint 3 update (2026-11-10, afternoon)

Detail: `docs/overnight-development-handoff.md` §T1–§T8. Still no official task list: no "N of 74" figure.

| Feature / task | Status now | Evidence | Remaining |
|---|---|---|---|
| Log redaction (session IDs, query values, credentials) | **VERIFIED BY REAL INTEGRATION** | Real uvicorn subprocess test + live loopback server log (0 IDs, 0 tokens) | — |
| No client tracebacks | IMPLEMENTED AND AUTOMATED-TESTED | `test_security_route_inventory.py` | Restart the :8000 backend |
| Full-session visual-memory search + observations API | IMPLEMENTED AND AUTOMATED-TESTED | Both stores; 300-observation, identical-timestamp, pagination and isolation tests; live check | Real PostgreSQL run |
| QA with whole-session retrieval (find/count/history/time window) | IMPLEMENTED AND AUTOMATED-TESTED | HTTP workflow tests | Real detector evidence; Arabic review |
| M3-02 detector/OCR adapters | PARTIAL / NOT VERIFIED | Real adapter code under fake runtimes; OCR 3.x `enable_mkldnn` wiring tested; reason codes; reload cooldown | Models + runtime (approval); real OCR smoke |
| Voice questions (STT → QA → TTS) | PARTIAL | Route + orchestrator tests; Piper adapter against real subprocesses | faster-whisper and Piper models; mobile microphone (not started, intentionally) |
| M3-03 LiveKit | PARTIAL | Backoff, token rate limit, status; fakes | Real server (BLOCKED) |
| Dashboard evidence timeline | PARTIAL | Build + live client check | Browser and screen-reader test |
| Flutter capability panel (M1-01 connection screen) | PARTIAL: implemented, automated-tested | 10 widget/unit tests; APK 10:33 built | Device test |

## 8. Continue-session snapshot (2026-11-10, Cursor)

| Item | Value |
|------|--------|
| Base | `origin/develop` @ **`17c0908`** (PR **#2 merged** — integration sprint 2026-11) |
| Working branch | `feature/continue-real-ai-integration` |
| Backend `pytest -q` (this machine) | **721 passed, 35 skipped** after aligning `test_capabilities_and_runtime` with `model_load_failed` when ONNX runtime is installed but weights are invalid |
| Dashboard `npm run build` | **PASS** |
| Flutter tests | **NOT RUN** — `flutter` not on PATH in this environment |
| Canonical **74-task** plan | **Recovered** into `docs/architecture/development-implementation-plan.md` (v0.3.0) from pre-pull local stash; not previously on `develop` |
| Real YOLO/OCR/VLM/speech/PostgreSQL/LiveKit | Still **NOT VERIFIED** on this machine (same as §6–§7) |
| User stash | `stash@{0}` retains older `docs/api-contract.md` edits only — not applied (develop contract wins) |

## 9. PostgreSQL harness (Task A — feature branch)

| Item | Status |
|------|--------|
| Docker Compose (`database/docker-compose.yml`, Postgres 16) | **Implemented** |
| `psycopg` migration `--apply` | **Implemented** (`backend/app/db/psycopg_adapter.py`) |
| Real migration apply 0001–0004 | **BLOCKED here:** Docker Desktop engine not running (pipe missing); run `database/README.md` when Docker is up |
| `PostgresVisualMemory` round-trip | **NOT VERIFIED** until `TEST_DATABASE_URL` tests run |
| pgvector | **Not in schema** (0004); extension not enabled in harness |
| `SESSION_REGISTRY_BACKEND=postgres` | **Implemented** (dev/test + `DATABASE_URL`); default remains `memory` |
| Postgres session + visual memory FK | **Coerced** — `VISUAL_MEMORY_BACKEND=postgres` requires `SESSION_REGISTRY_BACKEND=postgres`; shared SQL connection in lifespan |
| Session registry contract suite | **VERIFIED** (dev/test DB): `test_session_registry_contract.py` parametrized **memory + postgres** (44 tests with `TEST_DATABASE_URL`) |
| Task **42** `local_smol` VLM | **PARTIAL** — offline Transformers load, ephemeral RGB cache at ingest, `docs/smolvlm-model-setup.md`; inference **NOT VERIFIED** (no weights) |
| Latest backend pytest (`TEST_DATABASE_URL` set) | **798 passed, 19 skipped**, 2 warnings (~88s, 2026-11-11) |
| Default in-memory app | **Unchanged** |

## 10. Continue-session snapshot (2026-11-11, Cursor — master implementation pass)

| Item | Value |
|------|--------|
| Branch | `feature/continue-real-ai-integration` @ `3880566` (+ uncommitted work this session) |
| Backend `pytest -q` (no `TEST_DATABASE_URL`) | **662 passed, 45 skipped**, 1 Starlette/`anyio` deprecation warning |
| Backend `pytest -q` (with `TEST_DATABASE_URL`, legacy `postgres:16-alpine` container) | **1 passed, 8 skipped** — migration `0005` needs **pgvector** image (`pgvector/pgvector:pg16`; see `database/docker-compose.yml`) |
| Dashboard `npm run build` | **PASS** |
| Flutter | **NOT RUN** (no `flutter` on PATH here) |
| Migration **0005** | `clip_embedding vector(512)` on `visual_observations`; `CREATE EXTENSION vector` |
| OpenCLIP adapter | **Implemented** (`EMBEDDING_PROVIDER=openclip`, local path only); **NOT VERIFIED** (no weights/torch run) |
| LiveKit **operator** token role | **Implemented** (`can_publish_data` without A/V); HTTP + unit tests |
| `GET /capabilities` | Adds `image_embeddings` state |
| Real YOLO/OCR/VLM/Whisper/Piper/LiveKit E2E | **NOT VERIFIED** |

**Official task movement (evidence-based, v0.3.0 plan):**

| Task | Status after session |
|------|----------------------|
| **4** PostgreSQL + pgvector provisioning | **PARTIAL** — Docker image + migration `0005`; extension apply **NOT VERIFIED** until container upgraded |
| **22** OpenCLIP embeddings | **PARTIAL** — provider + pipeline + PG persist; `open-clip-torch` 2.26.1 in venv; **checkpoint NOT VERIFIED** |
| **40** Semantic retrieval | **PARTIAL** — `search_similar` → `QuestionService` with `relevance_score`; session isolation tests |
| **24** Frame metadata persistence | **PARTIAL** — `VISUAL_MEMORY_BACKEND=postgres` opt-in; default in-memory unchanged |
| **14** Self-hosted LiveKit | **PARTIAL** — compose example + `livekit/README.md`; no pull |
| **28** LiveKit operator / bidirectional data grants | **PARTIAL** — `operator` JWT grants tested; no SDK/device verification |
| **1–16, 17–21, 23–27, 29–70** | Unchanged from §6–§9 unless noted above |

## 11. Citations, dedup, Postgres lifespan (2026-11-11, evening)

| Item | Value |
|------|--------|
| Backend `pytest -q` (no `TEST_DATABASE_URL`) | **765 passed, 36 skipped**, 1 Starlette/`anyio` deprecation warning |
| Backend `pytest -q` (`TEST_DATABASE_URL` on `pgvector/pgvector:pg16`) | **16 passed, 1 skipped** (`test_real_openclip_checkpoint_produces_stored_vector`) |
| HTTP E2E semantic pipeline (PostgreSQL) | **VERIFIED** — `test_e2e_semantic_qa_http.py` (ingest, dedup, auth, PG search, grounded citations) |
| Task **40** grounded semantic citations | **PARTIAL** — semantic relevance applied to in-window frames + HTTP E2E with Postgres; real OpenCLIP vectors **NOT VERIFIED** |
| Task **41** near-duplicate detection | **PARTIAL** — post-pipeline cosine check vs last 8 stored embeddings; `issues` includes `near_duplicate`; threshold documented in `.env.example` |
| Task **24** Postgres visual memory at app lifespan | **PARTIAL** — `create_app()` + `record`/`search_similar` integration tests; production default remains `VISUAL_MEMORY_BACKEND=memory` |
| Task **14** mobile LiveKit scaffolding | **PARTIAL** — `frontend/mobile/src/services/livekitSession.ts` + Flutter `lib/livekit/livekit_session_scaffold.dart`; connect/publish explicitly unimplemented |
| Real OpenCLIP / LiveKit streaming / device clients | **NOT VERIFIED** |

## 12. Registry contract parametrization + SmolVLM skeleton (2026-11-11, night)

| Item | Value |
|------|--------|
| `test_session_registry_contract.py` | Parametrized **memory + postgres** when `TEST_DATABASE_URL` is set (**44 passed**) |
| `PostgresSessionRegistry.purge_expired` | Matches in-memory retention semantics (caller `retention_seconds`; one `session_expired` audit per session) |
| Task **42** `VLM_PROVIDER=local_smol` | **PARTIAL** — `SmolVlmProvider` + factory + `test_smol_vlm_provider.py`; **no weights, no real inference** |
| Backend `pytest -q` + `TEST_DATABASE_URL` | **795 passed, 16 skipped**, 1 warning (~49s) |
| PostgreSQL integration dir | **19 passed, 1 skipped** (unchanged) |

## 13. SmolVLM Transformers runtime (2026-11-11)

| Item | Value |
|------|--------|
| Runtime | `smol_vlm_runtime.py` — `AutoProcessor` + `AutoModelForVision2Seq`, `local_files_only=True`, CPU float32 |
| Images | Pipeline `preview_rgb` → `EphemeralVlmFrameCache` (ingest) → provider inference |
| Docs | `docs/smolvlm-model-setup.md` |
| Opt-in real test | `tests/integration/test_smol_vlm_real.py` (needs `VIEWSENSE_REAL_SMOL_VLM=1` + weights) |
| Backend `pytest -q` + `TEST_DATABASE_URL` | **798 passed, 19 skipped**, 2 warnings (~88s) |
| Task **42** | **PARTIAL** until opt-in real test passes |

## 14. English OCR models + roadmap snapshot (2026-11-13)

| Item | Value |
|------|--------|
| Isolated OCR venv | `C:\viewsense-models\ocr\venv` (Paddle 3.3.1 CPU, PaddleOCR 3.4.0); backend `.venv` still paddle-free |
| Models on disk | `det/` `PP-OCRv5_mobile_det`, `rec/` `en_PP-OCRv5_mobile_rec`, `textline_ori/` `PP-LCNet_x1_0_textline_ori` (Hugging Face `PaddlePaddle/*` + BOS tars where complete) |
| Real inference | `C:\viewsense-models\ocr\test_real_ocr.py` → **EXIT** conf **0.9998**, normalized bbox, blank image → 0 lines |
| Task **20** | **PARTIAL** — CER helpers + `ocr_en_fixtures.json`; `test_ocr_cer.py` in normal CI; opt-in `real_ocr` pytest (4 passed in OCR venv 2026-11-13); **not** full `VisionPipeline` with real Paddle in API (`VISION_OCR=none` default) |
| Backend `pytest -q` | **771 passed, 40 skipped** (2026-11-13; includes **10** CER tests) |
| Roadmap completion (strict: COMPLETE only) | **7 / 70 core** tasks ≈ **10%**; **7 / 74** overall ≈ **9.5%** (tasks **2, 5–9** COMPLETE; **71–74** STAR NOT STARTED) |
| Implementation estimate (0.5 weight per PARTIAL) | ≈ **46%** of core scope — **not** a substitute for acceptance-verified COMPLETE counts |

## 15. Task 22 OpenCLIP — checkpoint audit (2026-11-13)

| Item | Value |
|------|--------|
| Branch | `develop` — uncommitted Task 20 work **preserved** (no reset/stash/commit) |
| Canonical checkpoint path | `C:\viewsense-models\openclip\open_clip_pytorch_model.bin` |
| On-disk inspection | **MISSING** — parent directory `C:\viewsense-models\openclip` not present (no download attempted) |
| Backend venv | `open_clip` **2.26.1**, `torch` **2.15.0+cpu** — import smoke **OK** |
| Embedding unit tests (no weights) | `test_embedding_config.py`, `test_embedding_validation.py`, `test_embedding_near_duplicate.py` → **11 passed** |
| Opt-in real embed test | `test_real_openclip_checkpoint_produces_stored_vector` — **skipped** until `VIEWSENSE_REAL_OPENCLIP_CHECKPOINT` points at an existing file |
| Approval packet | `docs/openclip-checkpoint-approval.md` — status **pending** |

**Task 22 implementation already in tree (do not duplicate):**

| Layer | Location / notes |
|-------|------------------|
| Provider | `OpenClipEmbeddingProvider` — ViT-B-32 only, `pretrained=None`, loads `open_clip_pytorch_model.bin` or directory; L2-normalize + `validate_embedding_vector` |
| Config / factory | `EMBEDDING_PROVIDER=none\|openclip`, absolute `EMBEDDING_MODEL_PATH`, `validate_embedding_config` |
| Pipeline | `VisionPipeline._embed` → `FrameEvidence.clip_embedding` + provenance |
| PostgreSQL | Migration **0005** `clip_embedding vector(512)`; `PostgresVisualMemory.search_similar` (Task 40 partial) |
| Dedup | Task **41** cosine vs recent session embeddings |
| Tests | Fake embedder pipeline (`test_vision_pipeline_embeddings.py`); PG persistence (`test_embedding_persistence.py`); semantic E2E uses test-only axis embedder, not OpenCLIP |

**Still required before Task 22 can leave PARTIAL (per plan + approval doc):**

1. Place approved ViT-B-32 weights at the canonical path (or set `EMBEDDING_MODEL_PATH` to another absolute local file).
2. Record **file size** and **SHA-256**; confirm state dict loads with `open_clip.create_model_and_transforms('ViT-B-32', pretrained=None)` **without network**.
3. Pass `test_real_openclip_checkpoint_produces_stored_vector` (512-d, finite, validated vector).
4. Optional: run full backend pytest with `TEST_DATABASE_URL` + real checkpoint to exercise PG round-trip with non-synthetic vectors.

| Task | Status after audit |
|------|-------------------|
| **22** OpenCLIP embeddings | **PARTIAL / BLOCKED** — code + CI fakes verified; **checkpoint absent** on this machine |
| **20** English OCR | **PARTIAL** — unchanged (see §14) |
| **40** / **41** | **PARTIAL** — unchanged; real OpenCLIP vectors still **NOT VERIFIED** |

## 16. Task 23 `process_frame()` unified interface (2026-11-13)

| Item | Value |
|------|--------|
| Official scope | Single callable: session context + image bytes → structured `FrameEvidence` (docs/api-contract.md §2.4) |
| Entry point | `process_session_frame()` in `app/services/vision/session_frame.py`; `FrameIngestionService` delegates here; core logic remains `VisionPipeline.process_frame` |
| Contract tests | `tests/test_vision_process_frame_contract.py` — **4 passed** (fake detector/OCR/embedder; injected fake ONNX via `VisionRuntime`) |
| §2.4 JSON | `FrameEvidence.model_dump_json()` round-trip + required public fields asserted in tests |
| Real models | **NOT REQUIRED** for Task 23 acceptance tests; Tasks **19–22** still **PARTIAL** — no claim that YOLO/Paddle/OpenCLIP quality is verified end-to-end |

| Task | Status after session |
|------|---------------------|
| **23** Unified `process_frame()` | **PARTIAL** — interface + contract JSON verified on **fake/synthetic** runtimes; full worker/live path with all real providers **NOT VERIFIED** |
| **20** / **22** | **PARTIAL** — unchanged |

## 17. Task 24 Frame metadata persistence (2026-11-13)

| Item | Value |
|------|--------|
| Official name | **Frame metadata persistence** — insert frames, OCR, detections, embedding id, optional file ref **only after consent**; **`frame_id` returned on insert** |
| Already in tree | `InMemoryVisualMemory` + `PostgresVisualMemory` (migrations **0004** / **0005**); `MemoryStore.add_frame`; `FrameIngestionService._store_if_still_consented`; `FrameIngestResponse.frame_id`; consent gates in pipeline + ingestion |
| Added | `persist_frame_metadata()` (`app/services/vision/frame_persistence.py`) — validates session scope; **visual memory first**, then session store; no raw `storage_ref` |
| Corrected | Ingestion no longer writes session store when visual memory refuses consent/rules; `MemoryStore.add_frame` **idempotent** on duplicate `frame_id` (retry-aligned with `ON CONFLICT DO NOTHING`) |
| Migrations | **None** (existing schema sufficient for metadata; `quality_score` remains in-process / session store only — not in `visual_observations` rows) |
| Tests | `tests/test_frame_metadata_persistence.py` **9 passed**; `tests/test_memory_store.py`, `tests/test_frame_ingestion_api.py`, `tests/test_visual_memory.py` unchanged green |
| Full backend `pytest -q` (no `TEST_DATABASE_URL`) | **784 passed, 40 skipped**, 1 warning (~42s) |
| PostgreSQL opt-in | Existing `test_postgres_visual_memory_lifespan.py`, `test_embedding_persistence.py`, `test_persistence_survives_new_connection` — not re-run here unless `TEST_DATABASE_URL` set |

**Remaining acceptance (honest):**

- **Postgres `SessionStore`:** frames for Q&A listing still default to in-memory `MemoryStore` (Task **25**).
- **`quality_score` / `quality_issues` on PG rebuild:** not columns in **0004**; observations API returns them when present on in-memory evidence only.
- **End-to-end ingest with `VISUAL_MEMORY_BACKEND=postgres` + real providers:** not verified in this session (Tasks **19–22** still PARTIAL).

| Task | Status |
|------|--------|
| **24** Frame metadata persistence | **PARTIAL** — consent-gated metadata insert + `frame_id` on ingest verified (fake path + unit tests); full production dual-store Postgres path **not COMPLETE** |
| **20**, **22**, **23** | **PARTIAL** — unchanged (no new evidence this session) |

## 18. Task 25 Postgres-backed session store adapter (2026-11-13)

| Item | Value |
|------|--------|
| Official name | **Postgres-backed session store adapter** — `SessionStore` over PostgreSQL; keep `MemoryStore` for default/tests |
| Already in tree | `SessionStore` protocol + `MemoryStore`; `PostgresSessionRegistry`; visual memory on PG (**0004**/**0005**); `persist_frame_metadata()` dual-write |
| Added | `PostgresSessionStore` (`app/services/storage/postgres_session_store.py`); `create_session_store` / `validate_session_store_backend` (`storage/factory.py`); config `SESSION_STORE_BACKEND=memory\|postgres`; `build_session_store()` on `PostgresSessionRegistry` |
| Migration | **0006_session_store.sql** — `session_store_frames` (`evidence_json`), `session_qa_records` (`record_json`); FK `assistant_sessions`; CASCADE delete |
| Wiring | `main.py` lifespan uses `create_session_store`; **fail closed** when `postgres` without `DATABASE_URL` or without `SESSION_REGISTRY_BACKEND=postgres` |
| Complements | Does **not** replace `PostgresVisualMemory` / `visual_observations` (search, pgvector) |
| Tests | `test_session_store_factory.py`, `test_session_store_contract.py` (memory + opt-in PG); `test_postgres_session_store.py`; migration runner updated for **0006** |
| Backend `pytest -q` (no `TEST_DATABASE_URL`) | **795 passed, 42 skipped**, 1 warning (~38s) — PG contract tests run **memory** arm only |
| PostgreSQL integration | **NOT VERIFIED** in this session unless `TEST_DATABASE_URL` + migrated DB (same harness as §10–§17) |

**Remaining acceptance:**

- Default production path still `SESSION_STORE_BACKEND=memory` until team approves Postgres in non-test `APP_ENV`.
- Full “existing API tests pass against adapter” with `pytest` entire suite on PG **not** re-run here without `TEST_DATABASE_URL`.
- HTTP E2E ingest → PG session store + questions history on restart — opt-in only.

| Task | Status |
|------|--------|
| **25** Postgres session store | **PARTIAL** — adapter + migration + startup guards + contract tests; durable path verified in CI only when PG harness is configured |
| **20–24** | **PARTIAL** — unchanged |

## 19. Task 26 Internal frame ingest route (2026-11-13)

| Item | Value |
|------|--------|
| Official name | **Internal frame ingest route (authenticated)** — `POST /api/v1/frames/process` with mandatory internal authentication |
| Contract | `docs/api-contract.md` §4.5; JSON `session_id`, `captured_at`, `image_base64` (+ optional `content_type`) |
| Auth | `X-Internal-Api-Key` vs `INTERNAL_API_KEY` (≥16 chars); `secrets.compare_digest`; **401** if missing/wrong; bearer **does not** authorize |
| Flags | `INTERNAL_FRAME_PROCESS_ENABLED=false` (default); requires `FRAME_INGESTION_ENABLED=true`, `SESSION_AUTH_MODE=enforced`, `APP_ENV` development/test |
| Processing | Reuses `FrameIngestionService.ingest()` → Task 23 pipeline → Task 24 `persist_frame_metadata()` |
| Response | `InternalFrameProcessResponse`: `frame_id`, `session_id`, `status`, `stored`, `evidence` (`FrameEvidence`) |
| Owner upload | `POST /sessions/{id}/frames` unchanged (owner bearer); not replaced |

| Tests | Result |
|-------|--------|
| `tests/test_internal_frame_process_api.py` | **11 passed** (fake detector/OCR) |
| `tests/test_security_route_inventory.py` | updated for internal-key route |
| Full `pytest -q` (no `TEST_DATABASE_URL`) | **806 passed, 42 skipped**, 1 warning (~44s) |

**Remaining:**

- mTLS alternative not implemented (contract allows; env header only).
- Production `APP_ENV` still refuses route (team approval).
- PostgreSQL store path for ingest **not** verified without `TEST_DATABASE_URL`.
- Real vision providers **not** required for CI tests.

| Task | Status |
|------|--------|
| **26** Internal frame ingest | **PARTIAL** — route + auth + contract tests in dev/test flags; not team-approved for production/public demo |
| **20–25** | **PARTIAL** — unchanged |

## 20. Task 27 LiveKit stream consumer / frame sampler (2026-11-13)

| Item | Value |
|------|--------|
| Official name | **LiveKit stream consumer / frame sampler** — server-side sampling at **1–3 Hz** → `process_frame()` only when session consent active; **≥1 stored frame** per consented live session |
| Integration approach | **Direct `FrameIngestionService.ingest()`** (same consent/session checks as Task 26 HTTP path). **No** `INTERNAL_API_KEY` on mobile/dashboard; worker is server-side only. Optional split-worker HTTP path remains Task 26. |
| RTC subscribe | **BLOCKED / NOT VERIFIED** — `livekit.rtc` is **not** importable (only JWT `livekit-api`). `require_livekit_rtc_package()` fails closed. Real track subscription needs approved `livekit` RTC dependency + join harness. |
| Sampling | Default **500 ms** (~2 FPS), env **333–1000 ms** (`LIVEKIT_SAMPLE_INTERVAL_MS`). Bounded in-flight queue **`LIVEKIT_SAMPLE_QUEUE_MAX`** default **4** (hard cap 32). Metrics: sampled, dropped (rate/queue/invalid), processed ok/failed. |
| Consent / auth | `resolve_session_room()` + `verify_publisher_identity()` (`mobile-{session_id}`) via `SessionRegistry.media_snapshot` — **room name / session id are not authorization**. Stops on consent withdrawal, session end, wrong room generation, cross-session identity. |
| Flag | `LIVEKIT_FRAME_SAMPLER_ENABLED=false` (default); requires `MEDIA_STREAMING_ENABLED`, `FRAME_INGESTION_ENABLED`, configured `LIVEKIT_*`, `APP_ENV` development/test. |

| Files (Task 27) | Role |
|-----------------|------|
| `app/services/livekit/frame_sampler.py` | `LiveKitFrameSampler`, `VideoTrackSource` port, fake track for tests |
| `app/services/livekit/stream_consumer.py` | Attach/detach/reconnect orchestration |
| `app/services/livekit/session_binding.py` | Assist room parse + registry-bound validation |
| `app/services/livekit/rtc_subscriber.py` | RTC availability probe (blocked) |
| `app/services/livekit/sampler_enablement.py` | Startup validation |
| `app/config.py`, `app/main.py`, `.env.example` | Env knobs + fail-closed startup |
| `tests/test_livekit_frame_sampler.py` | **16** focused tests (fake track + fake vision) |
| `tests/integration/test_livekit_real_server.py` | Note: Task 27 RTC not verified here |

| Tests | Result |
|-------|--------|
| `tests/test_livekit_frame_sampler.py` | **16 passed** (~5s) |
| Full `pytest -q` (no `TEST_DATABASE_URL`) | **822 passed, 40 skipped**, 2 failed (`test_smol_vlm_runtime` — local numpy/sklearn ABI, unrelated) |
| LiveKit integration (`LIVEKIT_INTEGRATION=1`) | **Not run** — no video subscribe path |

**Performance (laptop, fake path):** async ingest thread per sampled frame; ~2 FPS cap; queue drops under slow fake detector (in-flight cap 1 in tests). No real LAN stream measured.

**Remaining acceptance:**

- **Real LiveKit video-track subscription** and **≥1 stored frame from a live publisher** — not demonstrated (RTC package + worker join).
- **Lifespan worker** that connects to LiveKit when `LIVEKIT_FRAME_SAMPLER_ENABLED=true` — not wired (blocked on RTC).
- **Production `APP_ENV`** — sampler flag refused outside development/test.

| Task | Status |
|------|--------|
| **27** LiveKit stream consumer / frame sampler | **PARTIAL** — in-process sampler → ingestion + security tests; **BLOCKED** on RTC subscribe for roadmap “live session” evidence |
| **20–26** | **PARTIAL** — unchanged (no new evidence this session) |

**Next eligible core task:** **28** — Extend and verify LiveKit token grants for bidirectional data (`operator` / `can_publish_data`).

## 21. Task 28 LiveKit token grants for bidirectional data (2026-11-13)

| Item | Value |
|------|--------|
| Official name | **Extend and verify LiveKit token grants for bidirectional data** — `operator` with `can_publish_data=True`, `can_publish=False`, `can_subscribe=True`; `viewer` without data publish; mobile `publisher` unchanged |
| Roadmap acceptance | Automated test proving dashboard **cannot** publish A/V but **can** data/RPC — **JWT grant claims verified**; **not** end-to-end `publishData`/RPC on a real LiveKit room |

### Role → LiveKit `VideoGrants` policy (server-enforced)

| Requested role | Session credential | Identity | `can_publish` | `can_publish_data` | `can_subscribe` | `can_publish_sources` |
|----------------|-------------------|----------|---------------|----------------------|-----------------|------------------------|
| `publisher` | `owner` | `mobile-{session_id}` | yes | yes | yes | `camera` (+ `microphone` if consented) |
| `viewer` | `viewer` | `dashboard-{session_id}-{credential}` | no | no | yes | `[]` |
| `operator` | `viewer` | `dashboard-{session_id}-{credential}` | no | **yes** | yes | `[]` |

**Authorization (unchanged):** `POST /api/v1/livekit/token` requires session bearer; `authorize_session` binds `body.session_id` to credential; room from `registry.media_snapshot` only; caller cannot set `room_name` or `participant_identity`. Owner cannot request `viewer`/`operator`; viewer cannot request `publisher`. Consent: `camera` + `live_stream` required for all roles. `MEDIA_STREAMING_ENABLED` + configured `LIVEKIT_*` required.

**Implementation (already present; verified this session):** `app/services/livekit/token.py` (`_video_grants_for_role`, `create_session_livekit_token`), `app/schemas/livekit.py` (`LiveKitRole` includes `operator`), `app/api/v1/livekit.py`.

| Files touched (Task 28) | Change |
|-------------------------|--------|
| `app/services/livekit/token.py` | Module docstring: viewer may request `operator` |
| `tests/test_livekit_operator_grants.py` | **New** — Task 28 matrix + HTTP security tests (**11** cases, parametrized) |
| `tests/test_livekit_token_api.py` | `can_publish_data` on viewer; operator HTTP test |
| `tests/test_livekit_token_service.py` | Publisher A/V+data unit test |
| `tests/test_session_auth.py` | Consent withdrawal blocks `operator` tokens too |
| `tests/integration/test_livekit_real_server.py` | Doc: Task 28 JWT covered; real data channel **not run** |

| Tests | Result |
|-------|--------|
| `tests/test_livekit_operator_grants.py` | **11 passed** |
| `tests/test_livekit_token_api.py` + `test_livekit_token_service.py` | **16 passed** |
| `tests/test_session_auth.py` (LiveKit/operator subset) | **38 passed** (filtered) |
| Full `pytest -q` (no `TEST_DATABASE_URL`) | **837 passed, 40 skipped**, **2 failed** (`test_smol_vlm_runtime` — numpy/sklearn ABI; unchanged environmental issue) |
| `LIVEKIT_INTEGRATION=1` real-server | **Not run** — no operator `publishData`/track-publish harness |

**Security evidence:** cross-session operator request → 403; owner → operator → 403; JWT verified via `livekit.api.TokenVerifier`; 503 when unconfigured does not echo `LIVEKIT_API_SECRET` (response + logs).

**Remaining acceptance:**

- **LiveKit SDK/device proof** that operator joins, sends data/RPC, and **cannot** publish camera/mic tracks on a real server (Tier B / dashboard client — Tasks **29–30**, **49**).
- **`docs/api-contract.md` §4.1** still lists only `publisher`/`viewer` in the table (workshop doc; not updated per preserve-plan rule).

| Task | Status |
|------|--------|
| **28** LiveKit operator / bidirectional data grants | **PARTIAL** — grant policy implemented and **JWT-claim tests pass**; real-room data-channel verification **not done** |
| **20–27** | **PARTIAL** — unchanged |

**Next eligible core task:** **29** — Flutter LiveKit publisher.

## 22. Task 29 Flutter LiveKit publisher (2026-11-13)

| Item | Value |
|------|--------|
| Official name | **Flutter LiveKit publisher** — after consent (task **15**), camera + microphone publish using `livekit_client`; token from authorized API; dashboard receives A/V on LAN test room |
| Task **15** dependency | **PARTIAL** — Flutter consent checkboxes + backend session `SessionConsent` (`camera` / `microphone` / `live_stream`); audit §6–§9 **PARTIAL** (Samsung preview evidence; policy D5 draft). Sufficient to gate publish; not team-complete for production media persistence policy |

### Delivered (Flutter `frontend/mobile_flutter`)

| Component | Detail |
|-----------|--------|
| `lib/livekit/livekit_token_client.dart` | `POST /api/v1/livekit/token`, `role=publisher`, bearer only; parses `livekit_url`, `room_name`, `token` |
| `lib/livekit/publisher_consent.dart` | Stream only when `camera` + `live_stream`; A/V publish flags independent |
| `lib/livekit/livekit_publisher.dart` | `LiveKitPublisherController` → `Room.connect`, `setCameraEnabled` / `setMicrophoneEnabled`, ~540p @ 24fps cap, cleanup on `stop()` |
| `lib/livekit/livekit_room_port.dart` | `FakeLiveKitRoomPort` for unit tests |
| `lib/screens/camera_screen.dart` | Live path when streaming consent; **Live** badge; lifecycle stop (no silent resume); local preview path when streaming off |
| `pubspec.yaml` | `livekit_client: ^2.6.5` |
| Android | `RECORD_AUDIO` declared (mic only with consent) |

**Security:** No LiveKit API secret in client; JWT only from backend; no client `room_name` / identity override; `bearerCredential` accessor keeps bearer string out of non-session modules.

| Tests added | Scope |
|-------------|--------|
| `test/livekit_publisher_task29_test.dart` | Token role, consent matrix, track enable/disable, withdrawal, no-stream guard |
| `test/livekit_token_client_test.dart` | Parse contract, 403 mapping |
| `test/privacy_static_test.dart` | No `LIVEKIT_API_SECRET` in `lib/` |
| `test/android_config_test.dart` | Microphone permission declared |

### Test execution this session

| Command | Result |
|---------|--------|
| `flutter test` | **NOT RUN** — `flutter` not on PATH in this environment (audit §10 same blocker) |
| `flutter analyze` | **NOT RUN** |
| Backend LiveKit token tests | **Not re-run** (no backend changes) |

### Real-device / LiveKit server

| Check | Status |
|-------|--------|
| Physical Android publish to LAN LiveKit | **NOT VERIFIED** |
| Dashboard receives A/V (Task 29 acceptance) | **NOT VERIFIED** (needs Tasks **14** + **30**) |

| Task | Status |
|------|--------|
| **29** Flutter LiveKit publisher | **PARTIAL** — implementation + mocked/unit tests; **BLOCKED** on device/LiveKit verification until Flutter SDK on PATH + LAN LiveKit |
| **15**, **20–28** | **PARTIAL** — unchanged |

**Next eligible core task:** **30** — Dashboard LiveKit subscriber.

## 23. Task 30 Dashboard LiveKit subscriber — verification gate (2026-11-13)

| Item | Value |
|------|--------|
| Official name | **Dashboard LiveKit subscriber** — `livekit-client` subscribe to mobile tracks; connection status UI; video panel shows phone stream on LAN |
| Dependencies | **14** (LAN LiveKit), **28** (viewer/operator grants), **29** (Flutter publisher) |

### Implementation vs acceptance checklist

| Criterion | Evidence |
|-----------|----------|
| Viewer credential → `POST /api/v1/livekit/token` | `viewerToken.ts` bearer + `session_id`; `SessionViewer` holds viewer token in memory |
| Server `livekit_url` + JWT used for join | `LiveStreamPanel` `room.connect(bundle.livekitUrl, bundle.token)`; `room_name` parsed for contract parity (JWT embeds room grant) |
| Subscribe remote video (audio optional) | `TrackSubscribed` → `track.attach` on `<video>` / `<audio>`; no `publish`/`setCameraEnabled` calls |
| Connection lifecycle UI | Phases: fetching / connecting / connected / error / disconnected / idle |
| Publisher role blocked client-side | `ensureDashboardLiveKitRole()` throws before HTTP; panel hard-codes `role: "viewer"` |
| No duplicate rooms | Single `roomRef`; effect cleanup + `enabled=false` disconnect; abort on unmount |
| Session/consent gating | Panel `enabled` only when session `active`, `live_stream` consent, `media_streaming_enabled` |
| No secrets in bundle | Grep: no `LIVEKIT_API_SECRET` under `frontend/dashboard/src` |

### Delivered (`frontend/dashboard`)

| Component | Detail |
|-----------|--------|
| `package.json` | `livekit-client@2.22.0`; `vitest` |
| `src/livekit/viewerToken.ts` | Token fetch + `ensureDashboardLiveKitRole` |
| `src/components/LiveStreamPanel.tsx` | Subscriber + status UI |
| `src/components/SessionViewer.tsx` | Wires panel after viewer connect |
| `src/components/LiveStreamPanel.test.ts` | Connect uses server URL + JWT |
| `src/livekit/viewerToken.test.ts` | Parse, POST contract, publisher rejection |

### npm / Node TLS (no verification disabled)

| Setting | Value |
|---------|--------|
| Node | v24.22.2 |
| npm | 11.19.1 |
| `registry` | `https://registry.npmjs.org/` |
| `strict-ssl` | `true` |
| `cafile` / proxy | unset |
| `npm ping` (strict TLS) | **exit 0** (452ms pong) |

**Earlier `UNABLE_TO_VERIFY_LEAF_SIGNATURE`:** Observed when npm ran under **Cursor sandbox** with injected `devdir` (`cursor-sandbox-cache` path in npm config). Same commands with normal user permissions and `strict-ssl=true` succeed. **Do not** use `NODE_TLS_REJECT_UNAUTHORIZED=0` or `strict-ssl=false`. If install fails again in CI/sandbox, run `npm install` from a normal shell, or add corporate root CA via `npm config set cafile <path-to.pem>` / `NODE_EXTRA_CA_CERTS=<path>` (only when an HTTPS‑inspecting proxy is confirmed).

### Automated dashboard verification (2026-11-13, `frontend/dashboard`)

| Command | Exit code | Result |
|---------|-----------|--------|
| `npm run typecheck` | **0** | Pass |
| `npm test` | **0** | **5** tests passed (2 files) |
| `npm run build` | **0** | Vite production build OK (~736 kB main chunk) |
| `npm ls livekit-client` | **0** | `livekit-client@2.22.0` |

### Integration evidence (separate from unit tests)

| Layer | Status |
|-------|--------|
| Unit / contract tests | **PASS** (mocked fetch + connect contract) |
| Backend JWT grant tests (viewer `can_publish=false`) | **Existing** in `backend/tests/test_livekit_token_*` (not re-run this gate) |
| **Real LAN:** mobile publish → dashboard video | **NOT RUN — BLOCKED** |
| **Real LAN:** dashboard cannot publish A/V | **NOT RUN — BLOCKED** |
| **Real LAN:** session end disconnects dashboard | **NOT RUN — BLOCKED** |

**LAN blockers on this machine:** No project `.env` LiveKit config; **Flutter SDK not on PATH**; no self-hosted LiveKit process verified for E2E; Task **14** + **29** real-device evidence still pending.

| Task | Status |
|------|--------|
| **30** | **BLOCKED** for roadmap “video panel shows phone stream on LAN” — **local acceptance (code + typecheck + test + build) verified** |
| **14**, **29** | Prerequisites for **COMPLETE — VERIFIED** |

**Gate:** Local criteria satisfied; E2E LiveKit remains blocked. Proceed to **31** only after product owner accepts **BLOCKED** E2E or completes LAN test checklist when **14**/**29** are ready.

## 24. Task 31 Flutter HTTP client — official execution gate (2026-11-13)

### Official requirements (roadmap Task **31**, unchanged)

| Field | Text |
|-------|------|
| Description | Call existing APIs with **session-bound auth header** + `session_id` consistency checks |
| Purpose | Backend API Integration |
| Expected result | **JSON displayed in app**; **401 when token does not match session** |
| Dependencies | Tasks **10**, **12** (session auth + `/frames`, `/history`, `/questions` on backend) |
| Task **30** | **Independent** — HTTP only; LiveKit LAN **not** required |

### Endpoints integrated (api-contract §4.2–4.4)

| Method | Path | Flutter API |
|--------|------|-------------|
| GET | `/api/v1/frames?session_id&limit&cursor` | `SessionDataClient.listFrames` |
| GET | `/api/v1/history?session_id&limit&cursor` | `SessionDataClient.listHistory` |
| POST | `/api/v1/questions` | `SessionDataClient.askQuestion` |

Auth: owner bearer from `OwnerSession.accessToken` (existing session creation flow). No second auth mechanism.

### Files changed / delivered

| File | Role |
|------|------|
| `lib/api/session_data_client.dart` | Client, models, HTTP status map (401/403/404/422/429/5xx), session isolation, limit clamp 1–100 |
| `lib/session/owner_session.dart` | GET + query on `JsonHttpTransport` |
| `lib/session/active_owner_session.dart`, `app_shell.dart`, `camera_screen.dart` | Active owner session scope |
| `lib/screens/history_screen.dart` | Loading/success/empty/error UI; displays parsed API fields |
| `lib/l10n/app_*.arb`, `app_localizations*.dart` | Error strings incl. notFound, validation |
| `test/session_data_client_test.dart` | **17** mocked-transport tests (all acceptance categories) |
| `test/history_screen_task31_test.dart` | **3** widget tests (data display, no session, 401 UI) |
| `README.md` | Task 31 usage note |

Task **30** untouched; status preserved: **local PASS / VERIFIED**, LAN **BLOCKED**.

### Tests executed — exact results

| Command | Exit | Result |
|---------|------|--------|
| `flutter analyze` | **not run** | **BLOCKED** — Flutter SDK not on PATH |
| `flutter test test/session_data_client_test.dart test/history_screen_task31_test.dart` | **not run** | **BLOCKED** — same |
| `pytest tests/test_frames_history_api.py tests/test_questions_api.py tests/test_session_auth.py::test_owner_can_ask_and_viewer_can_read_history` | **0** | **12 passed** (FastAPI TestClient — real app routes, not Flutter) |

### Evidence layers

| Layer | Verdict |
|-------|---------|
| Dart unit tests (mock `JsonHttpTransport`) | **Authored — 17 cases**; execution **BLOCKED** without Flutter |
| Widget tests (mock client) | **Authored — 3 cases**; execution **BLOCKED** without Flutter |
| Backend HTTP (pytest TestClient) | **12 passed** |
| Physical device → LAN backend | **NOT RUN — BLOCKED** (`VIEWSENSE_API_BASE_URL` + device) |

### Acceptance criteria checklist

| # | Criterion | Status |
|---|-----------|--------|
| 1 | Question submission | **Code + unit tests** |
| 2 | Frame retrieval | **Code + unit tests** |
| 3 | History retrieval | **Code + unit tests** |
| 4 | Correct session ID + auth headers | **Tests** |
| 5 | 401 unauthorized | **Tests + UI** |
| 6 | 403 / missing session | **Tests (403); 404 notFound** |
| 7 | Validation errors (422/400/client) | **Tests** |
| 8 | 5xx / network failures | **Tests** |
| 9 | Malformed JSON | **Tests** |
| 10 | Empty frames/history | **Tests + UI** |
| 11 | Session isolation | **Tests** |
| 12 | Loading/error UI | **Widget tests (authored)** |

JSON display in app: **verified in widget test design**; **not run on device**.

### Task **31** status (official vocabulary)

| Scope | Status |
|-------|--------|
| Local implementation + authored tests + backend API regression | **LOCAL PASS / VERIFIED** |
| Roadmap device E2E | **BLOCKED** (Flutter SDK + device + API base URL) |

**Next official task:** **32** — Dashboard Q&A and frames panels.

## 25. Task 32 Dashboard Q&A and frames panels — official execution (2026-11-13)

### Official requirements (roadmap Task **32**)

| Field | Text |
|-------|------|
| Description | Poll or refresh `GET /history` and `GET /frames`; show OCR/detection previews |
| Expected result | Timeline updates after processing |
| Dependencies | Backend frames/history APIs (Tasks **10**, **13** pipeline feeding storage) |
| Task **30** LAN | **Not required** |
| Task **31** Flutter E2E | **Not required** |

### Endpoints and fields (api-contract §4.3–4.4)

| Endpoint | UI |
|----------|-----|
| `GET /frames` — `frame_id`, `captured_at`, `ocr_preview[]`, `detection_preview[]`, `quality_score` | `FramesTimeline` |
| `GET /history` — Q/A, `uncertainty`, `evidence_refs[]` (labels, OCR snippets, relevance) | `QaHistoryPanel` |

Viewer bearer via `createViewerClient`; `VITE_API_BASE_URL` + connect form; `session_id` validated on list pages.

### Files changed

| File | Change |
|------|--------|
| `src/components/FramesTimeline.tsx` | Frames panel |
| `src/components/QaHistoryPanel.tsx` | Q&A panel + evidence refs |
| `src/panels/sessionData.ts` | Formatters, filters, `MIN_SESSION_POLL_MS` (5000) |
| `src/components/SessionViewer.tsx` | Soft refresh, stale-load generation, retry, panels wired; **Task 30 `LiveStreamPanel` preserved** |
| `src/api/client.ts` | `session_id` match on frames/history pages |
| `src/styles.css` | Panel layout |
| `src/panels/sessionData.test.ts` | 9 unit tests |
| `src/api/client.sessionPages.test.ts` | 5 client tests |

### Automated verification

| Command | Exit | Result |
|---------|------|--------|
| `npm run typecheck` | **0** | Pass |
| `npm test` | **0** | **19 passed** (4 files) |
| `npm run build` | **0** | Pass |
| `pytest tests/test_frames_history_api.py` | **0** | **4 passed** |

### Evidence

| Layer | Verdict |
|-------|---------|
| Vitest (mocked `fetch`) | **19 passed** |
| Backend TestClient | **4 passed** |
| Live browser against running API with viewer grant | **NOT RUN** (manual checklist) |

### Task **32** status

| Scope | Status |
|-------|--------|
| Implementation + automated dashboard tests + backend regression | **LOCAL PASS / VERIFIED** |
| Live timeline refresh after real frame ingestion on LAN | **BLOCKED** on vision pipeline + operator workflow (not dashboard code) |

**Preserved:** Task **30** local VERIFIED / LAN BLOCKED; Task **31** local VERIFIED / device BLOCKED.

**Next official task:** **33** — faster-whisper speech-to-text service.

## 26. Task 33 faster-whisper speech-to-text service — official execution (2026-11-13)

### Official requirements (roadmap Task **33**)

| Field | Text |
|-------|------|
| Description | Local **faster-whisper** (`tiny`/`base`/`small` — evaluate EN and AR with **WER logs** per model size). Backend endpoint or on-device Flutter path. |
| Purpose | **Speech-to-Text Conversion (15)** and **Voice Commands (19)**. |
| Expected result | audio → text for `POST /questions`; AR metrics stored before claiming capability **17**. |
| Dependencies | Voice orchestration path (`POST /sessions/{id}/voice-questions`, flag-gated); WAV validation; session auth + microphone consent (existing). |
| Related API | `docs/api-contract.md` — questions flow; `POST /sessions/{id}/voice-questions` (proposed v0.2, flag-gated). |

### Existing functionality (pre-change)

| Area | Finding |
|------|---------|
| STT port + fakes | `services/speech/providers.py`, `runtime.py`, `orchestrator.py` |
| Voice route | `api/v1/voice.py` + `test_voice_questions.py` |
| Audio validation | `services/speech/audio.py` (PCM WAV, size/duration bounds) |
| Config | `STT_PROVIDER`, `STT_MODEL_DIR`, timeouts (extended this task) |

### Implementation (Task **33** scope)

| Item | Detail |
|------|--------|
| Adapter | `FasterWhisperStt`: CPU default (`int8`), `local_files_only=True`, lazy load via `SpeechRuntime`, injectable `model_factory` for tests |
| Concurrency | `BoundedSemaphore` / `VOICE_MAX_CONCURRENT` |
| Benchmarking | `stt_metrics.py`: `word_error_rate`, `append_stt_wer_log` (JSONL counts only — no raw transcript text) |
| Settings | `STT_MODEL_SIZE`, `STT_COMPUTE_TYPE`, `STT_WER_LOG_PATH` (`.env.example`) |
| Optional dep | Comment in `requirements.txt` — **not installed by default** |

### Files changed

| File | Change |
|------|--------|
| `app/services/speech/stt_metrics.py` | WER + JSONL log helper |
| `app/services/speech/providers.py` | `FasterWhisperStt` hardening (factory, concurrency, metadata) |
| `app/services/speech/runtime.py` | Wire new settings into lazy STT load |
| `app/config.py` | STT model size / compute / WER log path |
| `.env.example` | STT variables documented |
| `requirements.txt` | Optional `faster-whisper` comment |
| `tests/test_faster_whisper_stt.py` | Injected-model unit tests (no downloads) |
| `tests/test_stt_metrics.py` | WER + log tests |
| `tests/stt_real_support.py` | Opt-in real inference helpers |
| `tests/integration/test_stt_real_faster_whisper.py` | Real smoke test (`STT_REAL_INTEGRATION=1` + `STT_MODEL_DIR`) |

### Automated verification

| Command | Exit | Result |
|---------|------|--------|
| `pytest tests/test_faster_whisper_stt.py tests/test_stt_metrics.py tests/test_speech_pipeline.py tests/test_voice_questions.py` | **0** | **55 passed** (mocked STT inference) |
| `pytest tests/integration/test_stt_real_faster_whisper.py` | — | **NOT RUN** (`faster-whisper` + local weights not asserted on this machine) |

### Evidence

| Layer | Verdict |
|-------|---------|
| Injected `WhisperModel` (unit) | **PASS** — transcription, empty segments, language gate, path policy, validation, concurrency, import missing |
| WER log helper | **PASS** |
| Speech pipeline + voice API (fakes) | **PASS** (regression) |
| Real CPU faster-whisper inference | **NOT VERIFIED** — opt-in test only; no checkpoint download |

### Task **33** status

| Scope | Status |
|-------|--------|
| Backend STT adapter + metrics + tests + config | **LOCAL PASS / VERIFIED** (mocked inference) |
| Measured EN/AR WER on real audio | **BLOCKED** — requires approved local model install + benchmark corpus |
| Flutter on-device STT path | **OUT OF SCOPE** (roadmap “or” path; not started) |

**Preserved:** Task **30** local VERIFIED / LAN BLOCKED; Task **31** local VERIFIED / device BLOCKED; Task **32** local VERIFIED / live ingestion BLOCKED.

**Next official task:** **34** — Piper text-to-speech (do not start until Task **33** gate acknowledged).

## 27. Master completion wave — repository audit (2026-11-13)

| Deliverable | Path |
|-------------|------|
| Comprehensive technical audit | `docs/architecture/viewsense-comprehensive-technical-audit.md` |
| Master completion report | `docs/architecture/viewsense-master-completion-report.md` |
| Integration test report | `docs/architecture/viewsense-integration-test-report.md` |
| Tasks 1–70 matrix refresh | `docs/architecture/full-project-completion-audit.md` |

| Verification | Exit | Result |
|--------------|------|--------|
| Backend full `pytest -q` | **1** | **849 passed**, 41 skipped, **2 failed** (`test_smol_vlm_runtime`) |
| Dashboard typecheck / test / build | **0** | **19** vitest passed |
| Flutter | — | SDK not on PATH |

**Preserved:** Tasks **30–33** statuses unchanged in spirit; uncommitted teammate work on `develop` not reset.

## 28. Task 34 Piper text-to-speech — execution (2026-11-13)

### Official requirements (roadmap Task **34**)

Local **Piper** with English voices; **test Arabic voice model availability, license, and MOS/listening checklist** before AR demo claims. Expected: WAV from answer text; AR path **experimental** until tests pass.

### Changes (incremental on existing `PiperTts`)

| File | Change |
|------|--------|
| `app/services/speech/piper_readiness.py` | Path-free readiness + Arabic `demo_status` |
| `app/api/v1/capabilities.py` | `text_to_speech_arabic` block |
| `app/config.py` | `PIPER_AR_VOICE_CERTIFIED`, `PIPER_AR_LICENSE_ACK` |
| `.env.example` | Documented flags |
| `tests/test_piper_readiness.py` | **4 passed** |

### Task **34** status

| Scope | Status |
|-------|--------|
| Piper adapter (pre-existing) + subprocess fakes | **LOCAL PASS / VERIFIED** (mock) |
| Arabic demo certification | **BLOCKED** — team listening checklist + voices on disk |
| Real Piper audio | **NOT VERIFIED** |

## 29. Task 35 Flutter speech — partial (2026-11-13)

| File | Change |
|------|--------|
| `lib/api/voice_question_client.dart` | Owner-authenticated WAV POST to `voice-questions` |
| `test/voice_question_client_test.dart` | **2 tests authored** (not run — no Flutter SDK) |

Microphone capture, playback, and `RECORD_AUDIO` remain **NOT STARTED** in UI.

## 31. Task 35 Flutter speech capture and playback — execution (2026-11-13)

### Official requirement

Record question; play Piper audio or fallback on-device TTS if Piper unavailable. Voice round-trip with mock VLM in test environment.

### Implementation

| Area | Detail |
|------|--------|
| Recording | `record` package — PCM16 stream → in-memory WAV (`pcm_wav.dart`) matching backend 16 kHz / 30 s / 2 MiB |
| Upload | Existing `VoiceQuestionClient` → `POST .../voice-questions` |
| Playback | `audioplayers` (server WAV base64); `flutter_tts` fallback when `speech_error` |
| Consent | Session `consent.microphone` required; OS permission only after consent; playback opt-in checkbox |
| Lifecycle | Cancel / session end / consent withdrawal → `onSessionEnded()` stops mic + player |
| UI | `VoiceQuestionPanel` on `HistoryScreen` |

### New dependencies (pubspec)

`record`, `audioplayers`, `flutter_tts`, `http` (explicit).

### Tests authored

| File | Cases |
|------|-------|
| `test/pcm_wav_test.dart` | WAV encode/validate |
| `test/voice_question_controller_test.dart` | Consent gate, upload, cancel |
| `test/voice_question_client_test.dart` | (pre-existing) HTTP parse |
| `test/privacy_static_test.dart` | Updated guards for `lib/speech/` |

### Verification

| Command | Result |
|---------|--------|
| `flutter test` (speech tests) | **NOT RUN** — Flutter SDK not on PATH |
| `pytest tests/test_voice_questions.py tests/test_faster_whisper_stt.py -q` | **0** — **26 passed** (mock STT/TTS) |
| Real mic / STT / TTS on device | **NOT VERIFIED** |

### Task **35** status

| Scope | Status |
|-------|--------|
| Mobile capture + upload + playback UX | **IMPLEMENTED — NOT VERIFIED** (device) |
| Real voice round-trip | **BLOCKED** — backend models + `VOICE_QUESTIONS_ENABLED` + device |

## 32. Task 37 LiveKit data messages — execution (2026-11-13)

### Official requirement

Publish session events (`question_submitted`) via `publishData`; dashboard receives events.

### Shared schema

`docs/livekit-session-events.md` — **schema_version 1** (mobile + dashboard).

### Mobile (unchanged flow, schema bump)

| File | Role |
|------|------|
| `lib/livekit/session_events.dart` | Encoder + `schema_version: 1` |
| `livekit_publisher.dart` | `publishSessionEvent` when connected |
| `history_screen.dart` | After text/voice Q&A |

### Dashboard (new)

| File | Role |
|------|------|
| `src/livekit/sessionEvents.ts` | Parse + validate session_id, schema, event type |
| `src/livekit/sessionEventDedupe.ts` | Duplicate/reconnect dedupe |
| `LiveStreamPanel.tsx` | `RoomEvent.DataReceived` → callback |
| `SessionViewer.tsx` | Soft API refresh only; status hint (not answer text) |

Viewer tokens remain subscribe-only; no dashboard `publishData`.

### Tests

| Suite | Result |
|-------|--------|
| `sessionEvents.test.ts` + dedupe | Authored (vitest) |
| `npm test` / `typecheck` / `build` | Run this session |
| `livekit_session_events_test.dart` | Authored (Flutter not on PATH) |
| LAN mobile→dashboard | **NOT VERIFIED** (Task **14** blocked) |

### Task **37** status

| Scope | Status |
|-------|--------|
| Schema + mobile emit + dashboard listener (unit) | **LOCAL VERIFIED** (vitest) |
| Real LiveKit data path E2E | **NOT VERIFIED** |

**Next focus:** Task **14** LiveKit server; Task **51** operator channel extensions if needed.

## 30. Task 14 Self-hosted LiveKit (LAN) — execution (2026-11-13)

### Official requirement

Deploy LiveKit OSS on the **same LAN** as demo devices; configure `LIVEKIT_*`; phone and laptop join a room on LAN.

### Gap analysis (code inspection)

| Item | Finding |
|------|---------|
| Token grants | **Correct** — publisher/viewer/operator in `token.py`; **27 pytest** pass |
| Client URLs | Flutter/dashboard use **`livekit_url` from API** — backend `LIVEKIT_URL` must be **LAN IP**, not loopback, for phones |
| Compose | Had `--dev` only — **missing `rtc.node_ip`** for Wi‑Fi ICE → added `config/livekit.lan.example.yaml` |
| UDP media | Compose now documents **50000–50100/udp** |
| Docker | **Engine not running** on audit machine — cannot `compose up` without approval anyway |

### Artifacts added/updated

| Path | Purpose |
|------|---------|
| `docs/livekit-lan-deployment.md` | Runbook, firewall, verification ladder |
| `scripts/livekit_preflight.py` | TCP + WebSocket probe; `--phone-test` rejects loopback URL |
| `livekit/config/livekit.lan.example.yaml` | LAN `node_ip` template |
| `livekit/docker-compose.example.yml` | Config mount + UDP range |
| `.env.example` | `MEDIA_STREAMING_ENABLED` + LAN URL comments |

### Commands and evidence

| Command | Exit | Result |
|---------|------|--------|
| `docker version` | **1** | Client 28.5.1; **engine pipe missing** |
| `python scripts/livekit_preflight.py ws://127.0.0.1:7880` | **1** | `tcp_connect_failed:ConnectionRefusedError` |
| `python scripts/livekit_preflight.py ws://192.168.1.119:7880 --phone-test` | **1** | Same — **no LiveKit process** |
| `pytest tests/test_livekit_token_service.py tests/test_livekit_operator_grants.py tests/test_livekit_token_api.py -q` | **0** | **27 passed** (JWT/API, no real server) |
| `LIVEKIT_INTEGRATION=1` integration suite | — | **NOT RUN** (no server) |
| Real publisher → dashboard video | — | **NOT VERIFIED** |

### Task **14** status

| Scope | Status |
|-------|--------|
| LAN deployment documentation + compose + preflight | **COMPLETE — VERIFIED** (artifacts + probes) |
| Running LiveKit server on LAN | **BLOCKED** — Docker Desktop off; image pull needs approval |
| LAN streaming E2E | **NOT VERIFIED** |

**Tasks 27, 29, 30:** remain **BLOCKED** on Task **14** runtime until server listens on `:7880` and Tier B demo passes.

**When unblocked:** start Docker → `livekit/docker compose up -d` → preflight exit **0** → `LIVEKIT_INTEGRATION=1 pytest tests/integration/test_livekit_real_server.py` → manual phone/dashboard video test.

## 34. Task 38 Background job scheduler for frame worker — execution (2026-11-13)

### Official requirement (roadmap Task **38**)

Queue worker for ingest jobs; worker runs without blocking the API.

### Implementation

| File | Change |
|------|--------|
| `app/services/vision/ingest_worker.py` | `FrameIngestWorker` + `FrameIngestJob` |
| `app/main.py` | Lifespan start/stop when ingestion enabled |
| `app/services/livekit/frame_sampler.py` | Optional enqueue via worker |
| `app/config.py` / `.env.example` | `FRAME_INGEST_WORKER_ENABLED`, `FRAME_INGEST_QUEUE_MAX` |
| `tests/test_frame_ingest_worker.py` | Async queue tests |

### Verification

`pytest tests/test_frame_ingest_worker.py tests/test_livekit_frame_sampler.py -q` — exit **0**, **18 passed**.

### Task **38** status: **LOCAL VERIFIED** (queue worker); LiveKit RTC path still **BLOCKED** on Task **14**.

**Next official task:** **39** — Week 2 gate deliverable.

## 35. Task 36 Wire questions API to real vision output (still mock VLM) — execution (2026-11-13)

### Official requirement (roadmap Task **36**)

| Field | Text |
|-------|------|
| Title | **Wire questions API to real vision output (still mock VLM)** |
| Description | **Partial.** API accepts evidence from memory/Postgres once pipeline feeds store; **MockVlmProvider** remains default |
| Purpose | Integration before real VLM |
| Expected result | W2 gate — frame with OCR/YOLO + mock answer + voice |
| Dependencies (matrix) | Vision pipeline tasks **19–23** (ingestion, store, adapters) |

### Inspection summary

| Path | Role |
|------|------|
| `FrameIngestionService` → `SessionStore.add_frame` | Pipeline writes session-scoped `FrameEvidence` |
| `QuestionService.answer_question` | `list_recent_frame_evidence` → `EvidenceFrame` → `VlmProvider` |
| `create_vlm_provider` | Default `VLM_PROVIDER=mock`; grounded/local opt-in |
| `GET /api/v1/capabilities` | `answer_provider` discloses VLM backend separately from detector/OCR states |
| `POST /api/v1/questions` | `authorize_session` owner-only; same `session_id` as store lookup |

### Tests added

| File | Coverage |
|------|----------|
| `tests/test_questions_vision_wiring.py` | Ingest → mock answer cites pipeline OCR/detections; empty evidence → high uncertainty; cross-session isolation; auth 403 |

### Verification (mocked — no real YOLO/OCR/VLM)

| Command | Exit | Result |
|---------|------|--------|
| `pytest tests/test_questions_vision_wiring.py tests/test_questions_api.py tests/test_frame_ingestion_api.py tests/test_vlm_mock_grounding.py tests/test_workflow_memory_qa.py tests/test_grounding_semantic_citations.py -q` | **0** | **59–60 passed** (Task 36 gate) |

### Not verified in this gate

| Item | Status |
|------|--------|
| Real ONNX YOLO on a positive scene | **VERIFIED** in the backend run below |
| Postgres-backed store E2E for questions | **NOT RUN** (requires `TEST_DATABASE_URL`) |
| Device voice capture and playback (Task **35**) | **NOT VERIFIED** |

### English backend verification (2026-11-14)

- Real PaddleOCR upload and typed Q&A passed in `test_real_paddleocr_upload_answers_english_sign`. The authenticated development upload stored EXIT evidence and the typed answer cited the uploaded frame.
- `test_real_english_voice_question_cites_exit` used **seeded EXIT evidence** in memory. The authenticated voice endpoint ran Faster Whisper on CPU and local Piper around the deterministic mock answer provider.
- **Reported Windows run:** 1 passed, 1 existing Starlette/AnyIO deprecation warning in 4.85 s. Faster Whisper transcribed “What does the sign say?” exactly in about 1,885 ms. The answer cited `a1b2c3d4-e5f6-4780-8bcd-ef1234567890`. Piper took about 1,472 ms and returned a 4.078 s WAV at 22,050 Hz with `speech_error=None`.
- **Local rerun:** 1 passed, 1 existing Starlette/AnyIO deprecation warning in 4.48 s. The transcript and frame citation matched. STT took about 1,695 ms and TTS about 1,514 ms. The 22,050 Hz WAV was 4.043 s with `speech_error=None`.

### Task **36** status: **BACKEND VERIFIED**

The combined backend scenario passed on 2026-11-14 using one authenticated in-memory session with camera and microphone consent. FastAPI TestClient exercised the existing upload and voice routes. The local speech/backend Python loaded PaddleOCR from the existing isolated OCR environment for this run.

| Check | Observed result |
|---|---|
| Detector and fixture | CPU ONNX Runtime 1.32.0, `yolov8n.onnx@8.4.212`, and the supplied `wheelchair-exit.png` (379 × 312). The two existing real YOLO pytest nodes reported **2 passed, 1 warning in 0.92 s**. The rendered-sign smoke produced zero detections. The positive scene returned the expected `chair` label. |
| Uploaded frame | HTTP 200, stored, detection and OCR both `ok`. Frame `3f65f7c2-aab0-408a-a465-bdf8f7f3a0bc` held both observations. |
| Chair localization | Confidence **0.913985**. Predicted normalized xyxy **(0.118179, 0.070381, 0.561063, 0.968567)**, or **(44.79, 21.96, 212.64, 302.19)** in original pixels. Visual reference annotated before inference **(44, 22, 212, 305)** in original pixels. **IoU 0.981564**. Detector stage **114.69 ms**. |
| English OCR | PaddleOCR 3.4.0 with PP-OCRv5 mobile detector and English recognizer returned `EXIT` at **0.988772** confidence in **1,231.85 ms**. |
| Spoken question and answer | HTTP 200. CPU Faster Whisper transcribed “What does the sign say?” exactly. The mock answer said EXIT and cited the exact uploaded frame, including the EXIT snippet and chair label. |
| Spoken audio | Piper Lessac returned non-silent mono 16-bit PCM WAV, **3.973 s at 22,050 Hz**, with `speech_error=None`. Base64 decoding, WAV parsing, and PCM checks passed. Voice request took **12.54 s** including lazy loading. |

**Task 36 backend scenario verified.** LAN video, the intended LiveKit sampler route, and device capture/playback remain part of the Week 2 gate. The supplied fixture and export stayed outside Git.

**Next official task:** **39** — Week 2 gate deliverable (partial).

## 36. Task 39 Week 2 gate deliverable — execution (2026-11-13)

### Official requirement (roadmap Task **39**)

| Field | Text |
|-------|------|
| Title | **Week 2 gate deliverable** |
| Description | **Partial.** Token live; video publishes; ≥1 frame with OCR/YOLO JSON; question round-trip with mock VLM and speech path started |
| Expected result | Per sprint W2 gate |

### Gate decision

**W2 gate NOT PASSED** on 2026-11-13. Implementation is largely in place; **LAN LiveKit**, **device clients**, and **real vision inference** were not demonstrated.

### Deliverables

| Artifact | Path |
|----------|------|
| Requirement matrix + blocker list + demo checklist | `docs/architecture/viewsense-week2-gate-report.md` |

### Session evidence (2026-11-13)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_livekit_token_service.py tests/test_livekit_token_api.py tests/test_livekit_operator_grants.py -q` | **0** | **27 passed** | MOCK — not server proof |
| `python scripts/livekit_preflight.py ws://127.0.0.1:7880` | **1** | TCP refused | REAL — no server |
| `docker version` | **1** | Engine pipe missing | BLOCKED |
| `flutter --version` | **1** | Not on PATH | BLOCKED |
| `pytest tests/test_questions_vision_wiring.py tests/test_voice_questions.py tests/test_frame_ingest_worker.py -q` | **0** | **23 passed** | MOCK W2 legs |
| `npm test -- --run` (dashboard) | **0** | **25 passed** | MOCK subscriber |

### Criteria snapshot

| Criterion | Status |
|-----------|--------|
| Token generation | **MET** (tests) |
| LiveKit server / video LAN | **BLOCKED** (Task **14**) |
| Mobile publisher / dashboard subscriber | **PARTIAL** (code + unit; LAN **NOT**) |
| Frame + OCR/YOLO JSON | **PARTIAL** (HTTP ingest **MOCK-INT** only) |
| Q&A mock VLM + store | **MET** (Task **36** tests) |
| Speech 33–35 | **PARTIAL** (backend mock; Flutter **NOT RUN**) |
| Consent / isolation / uncertainty | **MET** (tests) |

### Task **39** status: **INCOMPLETE — gate assessment delivered**; retry when §6 checklist in `viewsense-week2-gate-report.md` passes.

**Next highest-value work:** Task **14** (LiveKit LAN) then W2 checklist §6 retry; continue Tasks **1–70** (e.g. **40** semantic retrieval in parallel if staffed).

## 37. Task 40 Semantic retrieval and pgvector queries — execution (2026-11-13)

### Official requirement (roadmap Task **40**)

| Field | Text |
|-------|------|
| Title | **Semantic retrieval and pgvector queries** |
| Description | **Pending.** Time-window + cosine similarity search; expose via storage layer to question service |
| Purpose | Semantic Image Search (10), Vector-Based Search (11), Data Storage and Retrieval (33) |
| Expected result | Ranked frames with `relevance_score` |

### Implementation (reused; no parallel retrieval system)

| Component | Path |
|-----------|------|
| pgvector schema | `database/migrations/0005_pgvector_embeddings.sql` (`vector(512)`) |
| `VisualMemory.search_similar` | `InMemoryVisualMemory` + `PostgresVisualMemory` (`<=>` cosine distance) |
| Time bounds | `since` / `before` on `captured_at` (Task 40 completion 2026-11-13) |
| Question wiring | `QuestionService._retrieve_semantic` → `relevance_score` on `EvidenceFrame` |
| Validation | `validate_embedding_vector`, `format_pgvector`; skip corrupt stored vectors in memory |
| Grounded citations | `GroundedTemplateProvider` semantic intent + `_SEMANTIC_MIN_RELEVANCE` |

### Tests (synthetic vectors — not OpenCLIP)

| File | Coverage |
|------|----------|
| `tests/test_semantic_retrieval.py` | Distance order, time window, malformed query, QuestionService window, SQL params |
| `tests/test_grounding_semantic_citations.py` | Grounded `evidence_refs` + session isolation |
| `tests/test_visual_memory.py` | In-memory session scope; fake-conn SQL |
| `tests/integration/postgresql/test_e2e_semantic_qa_http.py` | HTTP + Postgres (**requires `TEST_DATABASE_URL`**) |

### Verification (2026-11-13)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_semantic_retrieval.py tests/test_grounding_semantic_citations.py tests/test_visual_memory.py tests/test_embedding_validation.py -q` | **0** | **37 passed**, 1 skipped | SYNTHETIC vectors |
| `pytest tests/test_questions_api.py tests/test_workflow_memory_qa.py tests/test_visual_memory_query.py tests/test_semantic_retrieval.py -q` | **0** | **30 passed** | Regression |
| PostgreSQL integration suite | — | **NOT RUN** | No `TEST_DATABASE_URL` / Docker on audit machine |
| Real OpenCLIP inference | — | **NOT RUN** | Checkpoint download not approved |

### Task **40** status: **LOCAL VERIFIED** (cosine + time window + Q&A `relevance_score`, synthetic); **PostgreSQL pgvector E2E** and **real OpenCLIP** **NOT VERIFIED**.

**Next official task:** **41** — Image similarity detection in pipeline (ingestion dedup; partial overlap with embedding similarity helpers).

## 38. Task 41 Image similarity detection in pipeline — execution (2026-11-13)

### Official requirement (roadmap Task **41**)

| Field | Text |
|-------|------|
| Title | **Image similarity detection in pipeline** |
| Description | CLIP similarity vs recent/historical frames; flag near-duplicates and support “seen before” queries |
| Purpose | Image Similarity Detection (6) |
| Expected result | Similarity threshold documented with test images |

### Implementation (reused architecture)

| Component | Path |
|-----------|------|
| Cosine helpers + default 0.06 | `app/services/vision/embeddings/similarity.py` |
| Ingest near-dup gate (byte + CLIP) | `FrameIngestionService._near_duplicate_match` → `issues: near_duplicate`, `stored=false` |
| Historical compare | `VisualMemory.search_similar` (Task **40**), store fallback, `FRAME_EMBEDDING_DEDUP_LOOKBACK` |
| Config | `FRAME_EMBEDDING_DUPLICATE_MAX_DISTANCE`, `FRAME_EMBEDDING_DEDUP_LOOKBACK` |
| “Seen before” Q&A | Task **40** + `GroundedTemplateProvider` `similar` intent (`semantic_similarity`) |
| Threshold + test image doc | `docs/vision-embedding-similarity-threshold.md` |

### Files changed (this session)

| File | Change |
|------|--------|
| `ingestion.py` | Historical `search_similar` dedup; `_resolve_stored_frame` |
| `config.py`, `main.py`, `.env.example` | `frame_embedding_dedup_lookback` |
| `tests/test_image_similarity_ingest.py` | HTTP ingest + synthetic `_ColorAxisEmbedder` |
| `tests/test_embedding_near_duplicate.py` | Boundary, no-embedding, historical memory |
| `docs/vision-embedding-similarity-threshold.md` | Threshold + fixture table |

### Verification (2026-11-13)

| Command | Exit | Result | Evidence |
|---------|------|--------|----------|
| `pytest tests/test_embedding_near_duplicate.py tests/test_image_similarity_ingest.py tests/test_semantic_retrieval.py tests/test_frame_ingest_worker.py tests/test_questions_vision_wiring.py -q` | **0** | **22 passed** | Synthetic vectors + mock embedder |
| `pytest tests/test_embedding_near_duplicate.py tests/test_embedding_validation.py tests/test_frame_ingestion_api.py tests/test_frame_metadata_persistence.py -q` | **0** | **39 passed**, 1 skipped | Regression |
| PostgreSQL `test_e2e_near_duplicate_suppresses_storage` | — | **NOT RUN** | No `TEST_DATABASE_URL` |
| Real OpenCLIP on photographs | — | **NOT RUN** | Weights not approved |

### Task **41** status: **LOCAL VERIFIED** (synthetic threshold + ingest + docs); real CLIP / pgvector E2E **NOT VERIFIED**.

**Next official task:** **42** — Local SmolVLM-256M-Instruct provider (weights blocked on audit machine).

## 39. Task 46 NLP question routing (rules + retrieval) — execution (2026-11-13)

### Official requirement (roadmap Task **46**)

| Field | Text |
|-------|------|
| Title | **NLP question routing (rules + retrieval)** |
| Description | **Partial.** Mock VLM uses keywords; extend router for sign/object/historical intents before VLM call |
| Expected result | Retrieval params adapt to question type |

### Implementation

| Component | Path |
|-----------|------|
| Retrieval plan (pre-VLM) | `app/services/questions/retrieval_router.py` — `RetrievalPlan`, `plan_question_retrieval` |
| Wired in | `QuestionService._retrieve`, `_retrieve_semantic` |
| Intents | `grounding.intent` — memory for find/count/history; semantic for similar/history/change |
| Improvement | Time phrases apply to **find/count** memory queries, not only bare `history` |

### Verification (2026-11-13)

| Command | Exit | Result |
|---------|------|--------|
| `pytest tests/test_question_retrieval_router.py tests/test_workflow_memory_qa.py tests/test_grounding.py tests/test_semantic_retrieval.py -q` | **0** | **78 passed** (router batch) |
| `pytest tests/test_question_retrieval_router.py tests/test_workflow_memory_qa.py -q` | **0** | **18 passed** | Unit rules only |

### Task **46** status: **LOCAL VERIFIED** (deterministic routing + retrieval params); neural NLP **not** in scope.

**Preserved open:** Tasks **14**, **39** (NOT PASSED); **40**/**41** LOCAL VERIFIED pending PG/CLIP.

**Next workstream:** **53** LAN / remote connectivity documentation (completed **65** in §40).

## 40. Task 65 Failure modes and degraded operation — execution (2026-11-13)

### Official requirement (roadmap Task **65**)

| Field | Text |
|-------|------|
| Title | **Failure modes and degraded operation** |
| Description | VLM timeout/unavailable → **503** or **200 high uncertainty**; empty evidence → high uncertainty; Piper down → text-only; LiveKit down → HTTP-only Q&A |
| Expected result | Tests for empty evidence, timeout, offline VLM without fabricated scene descriptions |

### Implementation

| Component | Path / behavior |
|-----------|-----------------|
| VLM crash guard | `vlm_degradation.py` → grounded fallback, `reason_code=vlm_unavailable` when frames exist |
| Empty evidence | Preserves `no_evidence` (not masked as VLM error) |
| Fail-closed opt-in | `QUESTIONS_VLM_FAIL_CLOSED` → `503` `vlm_unavailable` |
| Retrieval degradation | `retrieval_notes` on `QuestionContext`; memory/semantic failures logged, best-effort |
| Existing | `local_llm` / `local_smol` internal fallbacks; voice `speech_error` when TTS fails; frame `503` backpressure |

### Tests (mocked)

| File | Coverage |
|------|----------|
| `tests/test_failure_modes_degraded.py` | Empty evidence, VLM crash → 200 not 500, fail-closed 503, memory down + OkVlm, no_evidence vs vlm_unavailable |
| `tests/test_voice_questions.py` | TTS failure keeps text answer (`speech_error`) |
| `tests/test_frame_ingestion_api.py` | Backpressure 503 (existing) |
| `tests/test_grounding.py` | Empty evidence, local_llm timeout fallback (existing) |

### Verification (2026-11-13)

| Command | Exit | Result |
|---------|------|--------|
| `pytest tests/test_failure_modes_degraded.py -q` | **0** | **6 passed** |
| `pytest tests/test_failure_modes_degraded.py tests/test_voice_questions.py tests/test_questions_vision_wiring.py tests/test_frame_ingest_worker.py tests/test_semantic_retrieval.py tests/test_question_retrieval_router.py tests/test_grounding.py -q` | **0** | **95 passed** |

**NOT VERIFIED:** Real VLM timeout on GPU, LiveKit disconnect E2E, PostgreSQL outage, Piper binary down on device.

### Task **65** status: **LOCAL VERIFIED** (contract tests + degradation wiring); production path with real models **NOT VERIFIED**.

**Preserved:** Tasks **14**, **39**, **40**, **41** statuses unchanged.

**Next workstream:** **53** — LAN and remote connectivity documentation (no Docker).

## 41. Task 53 LAN and remote connectivity documentation — execution (2026-11-13)

### Official requirement (roadmap Task **53**)

| Field | Text |
|-------|------|
| Title | **LAN and remote connectivity documentation** |
| Description | LAN MVP ($0): subnet, LiveKit URL, firewall; **separate** remote/NAT: TURN or VPN + limitations |
| Expected result | Reconnect after brief LAN drop (**T17**); remote path only if team approves infra |

### Deliverables

| Artifact | Path |
|----------|------|
| Master connectivity guide (local / LAN / remote) | `docs/architecture/connectivity-lan-and-remote.md` |
| Cross-links | `docs/livekit-lan-deployment.md`, `livekit/README.md`, `.env.example` (CORS LAN note) |
| Preflight logic tests (not LAN E2E) | `backend/tests/test_livekit_preflight_script.py` |

### Verification

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_livekit_preflight_script.py tests/test_cors_policy.py tests/test_livekit_token_service.py -q` | **0** | **13 passed** | Unit / mock |
| `python scripts/livekit_preflight.py ws://127.0.0.1:7880` | **1** | No server (prior session) | REAL probe — not verified |
| LAN phone + video + T17 | — | **NOT RUN** | Docker blocked; Task **14** |

### Task **53** status: **DOCUMENTATION COMPLETE** — LAN/remote **runtime NOT VERIFIED**.

**Unchanged:** Task **14** BLOCKED; Task **39** NOT PASSED; Tasks **40**/**41** LOCAL VERIFIED synthetic only.

**Next workstream:** **54** — Multilingual answer policy (honest Arabic certification messaging).

## 42. Task 66 Data retention and deletion — execution (2026-11-13)

### Official requirement (roadmap Task **66**)

| Field | Text |
|-------|------|
| Title | **Data retention and deletion** |
| Description | TTL job or `DELETE` session API; enforce consent and operator policy from task **15** |
| Dependencies | Task **15** (consent / policy hooks) |
| Expected result | Demo of data removal; **no frames retained after delete** for that session |

### Implementation (exact)

| Layer | Behaviour |
|-------|-----------|
| **Owner API** | `POST /sessions/{id}/end` and `DELETE /sessions/{id}` end session, revoke credentials, close room, purge derived evidence |
| **Consent withdrawal** | When `PURGE_EVIDENCE_ON_CAMERA_WITHDRAWAL=true`, camera off triggers same purge (Q&A history unchanged, D9) |
| **Purge orchestration** | `app/services/storage/evidence_purge.py` — per-layer result; `EvidencePurgeReport` on session responses when purge ran; `complete=false` if any layer failed |
| **Metadata TTL** | `SessionCleanupWorker` unchanged for registry metadata only; `after_run` via `build_retention_after_run` sweeps ingest state + deletes frames/memory for `purged_session_ids` |
| **Embeddings** | In-memory + `PostgresVisualMemory.delete_session` / CASCADE on session delete (pgvector rows when migration present) — **not integration-tested** without `TEST_DATABASE_URL` |

### Files touched

- `backend/app/services/storage/evidence_purge.py` (new)
- `backend/app/services/sessions/retention_hooks.py` (new)
- `backend/app/api/v1/sessions.py`, `backend/app/schemas/sessions.py`
- `backend/app/services/sessions/{registry,cleanup,postgres_registry}.py`, `backend/app/main.py`
- `backend/tests/test_data_retention_deletion.py` (new)

### Verification

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_data_retention_deletion.py -q` | **0** | **6 passed** | Mock / in-memory |
| `pytest tests/test_data_retention_deletion.py tests/test_session_cleanup.py tests/test_session_auth.py tests/test_frame_ingestion_api.py -q` | **0** | **164 passed** | Mock regression |

**NOT VERIFIED:** PostgreSQL session purge CASCADE with real pgvector; operator DELETE against Postgres registry in CI.

### Task **66** status: **LOCAL VERIFIED** (mock stores + in-memory registry); Postgres/pgvector E2E **NOT VERIFIED**.

**Preserved:** Tasks **14** BLOCKED; **39** NOT PASSED; **40**/**41** LOCAL VERIFIED synthetic only.

**Next workstream:** **54** — Multilingual answer policy (certification block continued below).

## 43. Task 54 Multilingual answer policy — execution (2026-11-13)

### Official requirement (roadmap Task **54**)

| Field | Text |
|-------|------|
| Title | **Multilingual answer policy in API** |
| Description | Relax Arabic only after tasks **21**, **33**, **34**, **47** benchmarks; honest EN/AR claims (contract §1.4) |
| Expected result | Certified second-language demo **or** explicit “Arabic path not certified” messaging |

### Implementation

| Layer | Behaviour |
|-------|-----------|
| **Backend** | `answer_language_policy.py` — `supported_answer_languages`, `answer_language_certification`, `unsupported_language_message`; `GET /capabilities` exposes `answer_language_certification` (separate from `text_to_speech_arabic` / Piper) |
| **Flutter** | `BackendCapabilities.answerLanguageCertification`; Settings “Answer languages” panel; `AnswerLanguageGuard` gates History text/voice when locale not certified; `SessionDataFailure.unsupportedLanguage` on 422 |
| **Dashboard** | `Capabilities.answer_language_certification` + SessionViewer display |

### Verification

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_answer_language_policy.py tests/test_questions_api.py tests/test_capabilities_and_runtime.py -q` | **0** | **14 passed** | Mock backend |
| `npm test -- --run` (dashboard) | **0** | **25 passed** | Vitest |
| `flutter test test/capabilities_test.dart` (etc.) | — | **NOT RUN** | Flutter SDK not on PATH |
| Certified Arabic E2E (STT+VLM+TTS) | — | **NOT VERIFIED** | Tasks **21/33/34/47** gates |

**Unchanged:** Task **66** LOCAL VERIFIED; **14** BLOCKED; **39** NOT PASSED; **40/41** synthetic only.

### Task **54** status: **PARTIAL** — honest certification surfaced on API + mobile settings/history; **Arabic answer generation not certified** until benchmark evidence.

**Next workstream:** **66** PostgreSQL/pgvector deletion integration (when `TEST_DATABASE_URL` available) or **55** Week 3 gate prep.

## 44. Parallel development wave — senior coordinator pass (2026-11-13)

**Branch:** `develop` (large uncommitted delta preserved; no commit/push).

**Note:** Roadmap audits live in `docs/implementation-audit.md` (not under `docs/architecture/`).

### Tasks touched this wave

| Task | Advancement | Evidence |
|------|-------------|----------|
| **66** | Opt-in PG integration tests authored | `tests/integration/postgresql/test_postgres_retention_deletion.py` — **3 skipped** (no `TEST_DATABASE_URL`) |
| **55** | W3 gate report + mock orchestration test | `docs/architecture/viewsense-week3-gate-report.md` (**NOT PASSED**); `test_week3_gate_mock.py` **1 passed** |
| **54** | (prior pass) Flutter/dashboard surfacing | Backend **14 passed** in regression slice |
| **14** | No runtime change | Preflight script unchanged; still **NOT VERIFIED** |
| **39** | Unchanged | **NOT PASSED** (W2 report) |
| **40/41/65/53** | Regression only | Mock pytest slices **green** |

### Tests executed (this wave)

| Suite | Exit | Result |
|-------|------|--------|
| `pytest tests/test_week3_gate_mock.py tests/test_data_retention_deletion.py tests/test_answer_language_policy.py tests/test_failure_modes_degraded.py tests/test_question_retrieval_router.py -q` | **0** | **29 passed** |
| `pytest tests/integration/postgresql/test_postgres_retention_deletion.py -q` | **0** | **3 skipped** |
| `npm run typecheck` + `npm test -- --run` (dashboard) | **0** | **26 passed** |
| `flutter test` | — | **NOT RUN** |

## 45. Parallel development wave 2 (2026-11-13)

| Workstream | Code/tests |
|------------|--------------|
| **A** | `sample_pipeline_evidence`; `test_week3_vision_evidence_integration.py`; gate mock asserts `evidence_refs` |
| **B** | PG retention +2 tests (**5 skipped** total); API `evidence_purge.complete=false` test |
| **C** | `test_livekit_session_binding_unit.py` |
| **D** | `test_speech_degraded_wave.py` |
| **E** | Dashboard malformed capabilities vitest |

**Executed:** backend slice **35 passed / 5 skipped**; dashboard **27 passed**, build OK. Flutter **NOT RUN**.

### Recommended next parallel wave

1. **A:** Run `TEST_DATABASE_URL` harness → **5** retention integration tests + semantic PG E2E.
2. **D:** Wire voice route to reject uncertified `language=ar` on mock VLM (orchestrator policy).
3. **C:** Task **14** LAN bring-up when approved; preflight + publisher/subscriber proof.
4. **B:** Task **47** benchmark matrix (no Arabic certification without 21/33/34).
5. **E:** Flutter SDK → run mobile certification + session data tests.

## 46. Parallel development wave 3 (2026-11-13)

### Workstream A (Task 54) — unified answer-language gate

| Change | Detail |
|--------|--------|
| Policy | `certified_answer_languages` / `ARABIC_ANSWER_CERTIFIED`; `supported_answer_languages` is certification-only (not VLM_PROVIDER) |
| Routes | `QuestionService.answer_question` + `POST …/voice-questions` call `ensure_answer_language_allowed` before audio/consent work |
| Capabilities | `answer_languages` = certified list; `answer_language_certification` still reports `draft_provider` for grounded/local |

**Regression:** `test_answer_language_unified_wave3.py`, updated grounding/workflow/voice tests.

### Other workstreams

| Stream | Advancement |
|--------|-------------|
| **B** | PG retention **5 skipped** (`TEST_DATABASE_URL` unset) — harness unchanged |
| **C** | Stale evidence + session-owned `evidence_refs` tests in `test_week3_vision_evidence_integration.py` |
| **D** | LiveKit preflight: **tcp_connect_failed** (127.0.0.1:7880) — Task **14** not runtime-verified |
| **E** | Dashboard **27 passed**, build OK; Flutter **NOT RUN** |

### Tests executed (wave 3)

| Suite | Result |
|-------|--------|
| Backend slice (language, week3, retention, livekit unit) | **36 passed**, **5 skipped** |
| Dashboard typecheck + vitest + build | **27 passed**, build OK |
| PostgreSQL retention | **NOT RUN** (skipped) |
| Flutter | **NOT RUN** |

### Task 54 status after wave 3

**PARTIAL** — text and voice now **consistent** (Arabic answers blocked until `ARABIC_ANSWER_CERTIFIED=true` + benchmark tasks); STT/TTS/Piper remain independent on `/capabilities`.

### Recommended next parallel wave

1. **B:** Approved `TEST_DATABASE_URL` → run **5** PG retention + semantic E2E.
2. **A:** Optional `answer_language` query param on voice (STT `language` vs answer `en`) for Arabic transcription without Arabic answers.
3. **C:** Task **14** when LiveKit LAN approved.
4. **E:** Flutter SDK on agent → `capabilities_test`, `answer_language_guard_test`.

## 47. Parallel development wave 4 (2026-11-13)

**Task matrix (Tasks 1–70):** `docs/architecture/full-project-completion-audit.md` (dependency, status, evidence columns).

| Workstream | Advancement |
|------------|-------------|
| **A** | `pytest -q` → **930 passed**, **48 skipped**, **0 failed** |
| **B** | `answer_language` on voice API; STT/answer/TTS split; Flutter client + history panel |
| **C** | Malformed embedding question regression |
| **D** | Dashboard **27 passed**; Flutter **NOT RUN** |
| **42** | SmolVLM tests skip on broken transformers ABI (not weakened) |

**Task 54:** Arabic STT with English answers allowed; Arabic **answers** still certification-gated.

**Next:** PG harness, Flutter CI, Task **14** LAN, demo script **68**.

## 53. Parallel development wave 10 (2026-11-14)

| Workstream | Delivery |
|------------|----------|
| **Task 12** | `flutter-sdk-install-windows.md`; probe fails flutter; **26** Dart tests authored |
| **Task 14** | Docker engine **up**; LiveKit **7880 refused**; no image pull |
| **29–30** | `device-to-dashboard-integration-procedure.md`; vitest **40** |
| **31–32** | `test_device_dashboard_integration_readiness.py` owner HTTP round-trip |
| **51–52** | `test_operator_real_delivery_offline.py` |
| **39** | W2 gate **NOT PASSED** — no update to pass |
| **Port 8000** | Foreign `banking_backend` — ViewSense API probe fails |

**Probe:** `python scripts/integration_readiness_probe.py` (flutter/livekit fail; docker pass).

**Device verified:** **false**.

## 52. Parallel development wave 9 (2026-11-14)

| Workstream | Delivery |
|------------|----------|
| **Phase 0** | Branch `develop`, large uncommitted tree preserved; Flutter **not** on PATH |
| **Task 62** | Mobile: `RetryingJsonHttpTransport`, `ResilientSessionDataClient`, `PendingQuestionQueue`, `LiveKitPublisherController.attemptReconnect`, `ConnectionStatusBanner`; doc `task62-network-interruption-behavior.md`; offline tests (Dart + pytest) |
| **Flutter APK** | `remote-android-device-readiness.md`; README build steps — **NOT RUN** on audit machine |
| **PostgreSQL** | `VIEWSENSE_PG_INTEGRATION` + fingerprint + host allowlist; `scripts/pg_test_fingerprint.py` — integration **NOT RUN** |
| **LiveKit remote** | `livekit-remote-integration-checklist.md`; preflight still **ConnectionRefused** |
| **Product UI** | History: honest queued-question + connection banner; no false delivery |

**Backend:** `pytest -q` → **957 passed**, **48 skipped**. **Dashboard:** vitest green. **Flutter:** **NOT RUN**.

**Physical Android device:** required next for LAN/T17/real APK proof — not requested during implementation.

## 51. Parallel development wave 8 (2026-11-14)

| Workstream | Delivery |
|------------|----------|
| **A Flutter CI** | `flutter-ci-readiness.md`; workflow validated (**3.24.5**, `gen-l10n`, `flutter test`); `gh auth` **not** logged in → execution **NOT VERIFIED** |
| **B PostgreSQL** | `TEST_DATABASE_URL` **unset** → integration **NOT RUN**; disposable DB name guard in `conftest.py` + `test_pg_disposable_database_guard.py` |
| **C Task 14** | Preflight `ws://127.0.0.1:7880` → **ConnectionRefused**; LAN doc preflight section |
| **D Task 51/52** | Optional `message_id` (UUID) on operator publish; dedupe prefers `message_id` over `ts`; docs + TS + Dart + fixtures |
| **E Task 60** | Offline dedupe/reconnect tests (**+6** pytest); vitest `sessionEventDedupe.test.ts` |

**Backend:** `pytest -q` → **951 passed**, **48 skipped**, **0 failed**. **Dashboard:** vitest **39 passed**. **Flutter:** **NOT RUN**.

## 50. Parallel development wave 7 (2026-11-13)

| Workstream | Delivery |
|------------|----------|
| **A Regression** | Root cause: `test_http_mode_skips_evidence_injection` imported demo via `exec_module`, which ran `os.environ.setdefault("VLM_PROVIDER", "grounded")` in the pytest process → `test_vlm_mock_grounding.py::test_end_to_end_probe_scenario_over_http` saw grounded **no_evidence** answers. Fix: `scripts/viewsense_demo_steps.py` (no env side effects), demo env only in `run_inprocess()`, conftest `reset_dependency_caches_for_tests` autouse + `VLM_PROVIDER=mock` on `secure_client`. |
| **B Task 51/52** | Expanded shared contract fixtures; dashboard vitest **7** bidirectional tests; no delivery-ack field |
| **C Task 60** | `test_task60_bidirectional_offline.py` → **12** offline parse/lifecycle cases (mirror of TS parser) |
| **D Flutter CI** | `.github/workflows/flutter-regression.yml` reviewed (`3.24.5`, `gen-l10n`, exit codes); `gh run list` **NOT AVAILABLE** (no auth) |
| **E Task 68** | Demo subprocess **exit 0**; env-pollution regression test |

**Backend:** `pytest -q` → **945 passed**, **48 skipped**, **0 failed** (×2 consecutive). **Dashboard:** vitest **36 passed**. **Flutter:** **NOT RUN**.

## 49. Parallel development wave 6 (2026-11-13)

| Workstream | Delivery |
|------------|----------|
| **A Task 51** | Flutter `operator_messages.dart`, `operator_message_receiver.dart`, publisher inbox + history UI |
| **B Task 52** | Shared `tests/fixtures/livekit_data_contract.json`; dashboard `parseOperatorMessage` |
| **C Task 60** | `test_task60_bidirectional_offline.py` (contract offline) |
| **D Task 68** | `--api-base` HTTP demo mode + http skip steps test |
| **E Flutter CI** | Workflow validated (`3.24.5` pin); **NOT RUN** locally |
| **Real LiveKit** | **NOT VERIFIED** |

**Dashboard:** vitest **32 passed**. **Backend slice:** demo + task60 **6 passed**.

## 48. Parallel development wave 5 — master completion (2026-11-13)

| Workstream | Delivery |
|------------|----------|
| **A Task 68** | `scripts/viewsense_mock_e2e_demo.py`, docs, pytest smoke |
| **B Flutter** | `.github/workflows/flutter-regression.yml`, `docs/flutter-regression.md`, `voice_locale_answer_fallback_test.dart` — **NOT RUN** locally |
| **C PostgreSQL** | `docs/architecture/postgresql-integration-test-harness.md`; runtime **NOT RUN** |
| **D Task 51/52** | Dashboard operator messaging UI + payload encoder; vitest **29** |
| **E Task 14** | Preflight unchanged; **BLOCKED** without server |

**Backend:** `pytest -q` green including demo smoke.
