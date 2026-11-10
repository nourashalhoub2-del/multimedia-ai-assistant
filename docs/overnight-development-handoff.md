# Development Handoff — Sprint 3 (2026-11-10, afternoon)

> Earlier sections (Sprint 2, then the overnight handoff) follow below, unchanged.
> Labels: **VERIFIED BY REAL INTEGRATION** · **IMPLEMENTED AND AUTOMATED-TESTED** · **PARTIAL** · **BLOCKED** · **NOT STARTED**.

## T1. Act on these first

| # | Item | Who |
|---|---|---|
| U1 | **Restart the :8000 backend.** It still runs older code that **returns full Python tracebacks to any client on the LAN** when an unhandled error occurs (Starlette debug mode). Fixed in code (T3), but only effective after a restart | User |
| U2 | Approvals unchanged: onnxruntime plus a YOLO ONNX file; PaddleOCR (large); faster-whisper and model; Piper and voices; PostgreSQL; LiveKit/Docker; local LLM | User |
| U3 | Team decisions: D12 (frame upload), **evidence purge on camera withdrawal** (implemented as the default; reversible by setting), L2 Arabic wording review (labels, plurals, new templates) | Team |
| U4 | **New APK built (10:33)**, *not installed and not tested* (T6) | User, later |

## T2. Implemented this sprint

| Area | What | Status |
|---|---|---|
| Log redaction | Filter on `uvicorn.access`, `uvicorn.error` and every `app.*` logger: session UUIDs → `:id`, query values → `<redacted>`, `vs_…` → `vs_<redacted>`. Unhandled errors are now logged (type + redacted path) | **VERIFIED BY REAL INTEGRATION**: real uvicorn subprocess (test) and a live loopback server: 0 session IDs and 0 tokens in the access log |
| Client tracebacks (vulnerability) | Found by a new test: with `APP_DEBUG=true` (the default), clients received full tracebacks (exception text, server paths). Starlette debug is now always off; `APP_DEBUG` only enables server-side traceback logging in dev/test | IMPLEMENTED AND AUTOMATED-TESTED |
| Full-session memory search | `ObservationQuery`: label and text filters, time range, asc/desc, keyset cursors bound to the direction, limits. Same semantics in memory and PostgreSQL (two fixed parameterised statements; label index used) | IMPLEMENTED AND AUTOMATED-TESTED (both stores; PostgreSQL via a positional-parameter fake, **no real DB**) |
| `GET /sessions/{id}/observations` | Owner/viewer; derived evidence + provenance; 422 on a bad cursor or query | IMPLEMENTED AND AUTOMATED-TESTED; live loopback check |
| QA uses whole-session memory | Object/time questions pull up to 5 matching observations from the whole session. **Bug found and fixed:** a burst of recent frames could fill the 8-frame budget and evict the frame the user asked about; matched frames now have a reserved share. New: `count` intent with a per-position breakdown, time windows ("last 5 minutes", Arabic incl. Arabic-Indic digits), Arabic broken plurals | IMPLEMENTED AND AUTOMATED-TESTED (HTTP workflow: a dog seen 25 frames earlier is found; nothing invented) |
| Evidence purge | `/end` purges derived evidence even when ingestion is disabled; camera withdrawal purges (setting); each purge step is isolated so one failure doesn't block the others | IMPLEMENTED AND AUTOMATED-TESTED |
| Provider readiness | Path-free `ProviderUnavailable.reason` codes; runtime retries a failed model load after a cooldown and never rebuilds a healthy one; single initialisation under 8 concurrent threads; providers closed on shutdown; latency aggregates in `/capabilities` | IMPLEMENTED AND AUTOMATED-TESTED with **fake** `onnxruntime` / `paddleocr` modules: the real adapter code runs (RGB into YOLO, BGR into Paddle, letterbox → normalised box on a non-square image, malformed model, missing labels, CUDA refusal, Paddle 3.x Arabic+English) |
| Speech | Piper TTS adapter (no shell; text on stdin; timeout kill; output byte cap; WAV validated). Orchestrator: consent re-check between stages, uncertainty is **spoken**, synthesized-audio bounds, `speak=false`. `POST /sessions/{id}/voice-questions` (flag-gated, dev only, owner, mic consent before the body is read, rate and concurrency limits). Speech runtime with startup validation | Piper adapter **tested against real subprocesses** (stand-in scripts, not Piper); route IMPLEMENTED AND AUTOMATED-TESTED with fake STT/TTS. **No real speech model** |
| LiveKit | Per-room exponential retry backoff (base = retry interval, cap 15 min, never abandoned) plus a per-run cap; per-session token rate limit (429), counted only after authorisation; LiveKit status (counts only) in `/capabilities` | IMPLEMENTED AND AUTOMATED-TESTED (fake room service); `MEDIA_STREAMING_ENABLED=false` unchanged; **no server** |
| Security inventory test | With every optional route mounted: each non-public route rejects missing, Basic, empty and forged bearer credentials (401, no token or traceback in the body); owner-only routes deny viewers and other owners; termination revokes everything | IMPLEMENTED AND AUTOMATED-TESTED |
| Dashboard | `EvidenceTimeline`: server-side label/text search, order, cursor paging, request cancellation, per-observation detection counts, "not analysed" vs "none detected", quality warnings, detector version, `dir="auto"`/`lang` for Arabic OCR; backend health indicator; credential-expiry handling clears data; legacy frame list kept in a collapsible fallback | Build OK; live client check 10/10; **no browser or screen-reader test** |
| Flutter | `BackendCapabilities` model + GET-only `CapabilitiesClient` (no credentials, bounded read, strict parsing). The Settings placeholder became a "Backend features" panel: user-started check only, live-region status, en/ar strings, voice shown as available only when enabled **and** STT ready | 10 new tests; analyze clean; **not run on the phone** |

## T3. Security changes

1. No client tracebacks (Starlette debug always off).
2. Access/app log redaction (IDs, query values, credentials).
3. Unhandled errors logged by type and redacted path only.
4. Derived evidence purged on end and on camera withdrawal.
5. Voice route: dev-only flag, owner, microphone consent before reading the body and re-checked mid-processing, size/duration/rate/concurrency limits, audio never stored.
6. LiveKit token rate limit.
7. Route inventory regression test.
8. Bounded cursor and query sizes on observations (server and dashboard).

## T4. Files

**Backend added:**
- `app/core/log_redaction.py`
- `app/services/memory/query.py`
- `app/api/v1/{observations,voice}.py`
- `app/services/speech/{piper,runtime}.py`
- tests (7 new files, 56 tests):
  - `test_log_redaction.py` (6)
  - `test_visual_memory_query.py` (10)
  - `test_workflow_memory_qa.py` (6)
  - `test_vision_providers_fake_runtime.py` (6)
  - `test_voice_questions.py` (16)
  - `test_livekit_readiness.py` (6)
  - `test_security_route_inventory.py` (6)

**Backend modified:**
- `app/{config,main}.py`
- `app/api/{deps,router}.py`
- `app/api/v1/{sessions,livekit,capabilities}.py`
- `app/core/handlers.py`
- `app/schemas/vlm.py`
- `app/services/memory/visual_memory.py`
- `app/services/grounding/{intent,evidence,labels}.py`
- `app/services/vlm/grounded_provider.py`
- `app/services/questions/question_service.py`: it previously had corrupted `\r\r\n` line endings (pre-existing, from before this session), now normalised to CRLF
- `app/services/vision/{providers,onnx_yolo,adapters,factory,ingestion}.py`
- `app/services/speech/orchestrator.py`
- `app/services/livekit/{room_control,room_control_factory}.py`
- `tests/test_speech_pipeline.py`: its fake TTS now returns a valid WAV; the old `b"RIFF"` is correctly rejected by the new output validation

**Dashboard:** `src/api/client.ts`, `src/components/SessionViewer.tsx`, `src/components/EvidenceTimeline.tsx` (new), `src/styles.css`.

**Flutter:**
- `lib/session/capabilities.dart` (new)
- `lib/screens/settings_screen.dart`
- `lib/l10n/app_{en,ar}.arb` and the regenerated `app_localizations*.dart`
- `test/capabilities_test.dart` (new)
- `test/navigation_test.dart` (the pinned "Connection status not available yet" text was replaced by the new panel assertion)

**Docs and config:** `docs/api-additions-2026-11.md` (new), `docs/api-contract.md` (one "proposed 0.2.0" changelog row; no semantic change), `.env.example` (new safe defaults), this handoff, `docs/implementation-audit.md`.

**Dependencies:** none added this sprint.

## T5. Tests (final)

| Suite | Result |
|---|---|
| Backend `pytest -q` | **721 passed, 35 skipped, 0 failed** (start of sprint: 665 / 35) |
| Skipped (unchanged, never counted as passes) | 20 PostgreSQL registry · 10 LiveKit real server · 1 LiveKit clock skew · 1 visual memory on a real DB · 3 real vision models |
| Intermittent failure | **Not reproduced**: a clean loop of 15 full runs with no concurrent edits gave 15/15 identical results. **Still unresolved**: the single earlier failure (Sprint 2) was never identified. New observation: 1 of the 15 runs took **5 min 55 s** instead of ~35 s, cause unknown. Candidates are the subprocess-based tests (real uvicorn start, Piper stand-in timeouts) under machine load. Watch for it |
| Flutter `flutter analyze --no-pub` / `flutter test --no-pub` | No issues / **66 passed** (was 56) |
| Dashboard `npm run build` | OK |
| Live loopback check (127.0.0.1:8766, scratchpad `live_check2.mts`) | 10/10 PASS; access log contained 0 session IDs and 0 tokens; server stopped |

## T6. Flutter APK

`flutter build apk --debug --no-pub --dart-define=VIEWSENSE_API_BASE_URL=http://192.168.10.210:8000/api/v1/` → `frontend/mobile_flutter/build/app/outputs/flutter-apk/app-debug.apk`, **10:33**, SHA-256 `2a9c66801a50f7c8dbf1c0605d6f8ca309ecadfefc0016deb83590c5b23c408e`.

- Merged-manifest permissions: INTERNET, CAMERA, ACCESS_NETWORK_STATE (plus Android's internal dynamic-receiver permission). **No RECORD_AUDIO.**
- **Not installed and not tested.** The camera code is unchanged; only Settings has new UI.

Samsung checks when convenient (after the overnight §4 checklist):
1. Settings → Check connection with the backend running → "Backend reachable.", Object detection "Not set up", Voice "Off", Live streaming "Off".
2. Same with the backend stopped → the "could not be reached" message.
3. Arabic and TalkBack: the status is announced.

## T7. Not verified (no service or model)

Real YOLO/OCR inference · faster-whisper · Piper · local LLM · PostgreSQL · LiveKit server and media · any phone behaviour of the new APK · dashboard in a browser or with a screen reader.

## T8. Next coding tasks

1. After approval: run the real-model integration tests and send one consented photo through the frame route. Record latency from `/capabilities`.
2. psycopg adapter for `SqlConnection`, then run the visual-memory query SQL on a disposable database.
3. Dashboard: optional Arabic UI strings (the dashboard UI is English; Arabic **content** renders RTL-safe).
4. A Flutter frame sender (only after D12 approval) behind a build flag and per-session opt-in.
5. Wire `LocalLlmProvider` to pinned retrieval and the `find`/`count` intents (it still uses the base classifier).

---

# Development Handoff — Sprint 2 (2026-11-10, daytime)

> The previous night's handoff follows below, unchanged ("Overnight Development Handoff").
> Status labels: **VERIFIED** (real code ran on real inputs) · **NOT INTEGRATION-TESTED** · **PARTIAL** · **BLOCKED** · **NOT STARTED**.

## S1. Blockers and approvals needed

| # | Blocker | Needed from |
|---|---|---|
| A1 | **No detector or OCR model.** Approve `onnxruntime` (~15 MB) + one YOLO ONNX file (~11 MB, AGPL-3.0) → object detection can be verified. See `docs/vision-model-setup.md` | User |
| A2 | PaddleOCR needs `paddlepaddle` (~100–200 MB) + model dirs; Arabic OCR additionally needs evaluation | User |
| A3 | **D12 decision**: accept the flagged owner-upload route (`docs/frame-ingestion-contract.md`) for development, or require the LiveKit worker path | Team |
| A4 | STT/TTS runtimes and voices (faster-whisper, Piper): still blocked, untouched this sprint | User |
| A5 | Local LLM server; PostgreSQL; LiveKit/Docker: unchanged from the night's B4–B6 | User |
| A6 | Arabic label names and new Arabic templates are **drafts** (L2 native review) | Team |
| A7 | **Restart uvicorn** to load this sprint's code (the :8000 instance was not restarted by me) | User |

## S2. What was implemented

| Area | Implementation | Status |
|---|---|---|
| Image decoding | `vision/decoder.py`: Pillow decoder runs the existing preprocessing plan on real pixels. Decoded format and size must match the validated header. Pillow's bomb guard is set to the validated pixel bound. Corrupt streams → `corrupt`. RGBA/greyscale/16-bit → RGB | **VERIFIED**: all 8 EXIF orientations match `ImageOps.exif_transpose` byte-for-byte; PNG/JPEG/WebP |
| Frame quality | `frame_quality`: brightness + Laplacian sharpness → `quality_score`, `image_too_dark`, `image_blurry`, `image_overexposed` | VERIFIED on generated images; thresholds are heuristics, not calibrated on camera frames |
| YOLO on ONNX | `vision/onnx_yolo.py`: letterbox, v8/11 `(1,84,N)` and end-to-end `(1,N,6)` decoding, class-aware NMS, un-letterbox, safe `names` metadata parsing (`ast.literal_eval`), CPU/CUDA selection, thread limits, absolute-path-only | Pre/post-processing **VERIFIED** on synthetic tensors; **real model NOT RUN (A1)** |
| OCR | Row-based reading order with RTL rows read right-to-left. PaddleOCR adapter parses both 2.x and 3.x outputs, passes BGR (was RGB) and records the version | Parsing VERIFIED on representative structures; **engine NOT RUN (A2)** |
| Pipeline | Per-step timeouts (bounded executor), per-step latency, `issue` codes (`timeout`, `invalid_output`, …), quality signals, decoder provenance, cooperative cancellation between stages | VERIFIED with fakes and the real decoder |
| Vision runtime | `vision/factory.py`: settings-driven providers; startup **fails closed** on missing model files; lazy loading; load failures reported as `unavailable` with a reason | **VERIFIED through the real app lifespan**: dummy `.onnx` + no onnxruntime → detector `unavailable`, frame `status: unavailable`, nothing stored |
| Frame ingestion | `POST /sessions/{id}/frames` (D12-B), **not mounted unless `FRAME_INGESTION_ENABLED=true`** (dev/test + enforced auth only). Owner-only, consent first, streamed size cap, MIME and timestamp checks, per-session rate limit and sampling, one in-flight frame per session, global backpressure 503, duplicate suppression, consent re-check before storing, correlation IDs, content-free logs | VERIFIED: 25 API tests and a live loopback run (§S4). Detector/OCR fakes only |
| Evidence retention | `MemoryStore` per-session cap (oldest evicted). Derived evidence deleted on `/end` and by a cleanup sweep after expiry; visual-memory TTL purge | VERIFIED (in-memory) |
| Grounded QA | Counts and plurals, image-relative positions (left/middle/right), **find-object questions** in en/ar ("is there a chair?", "أين الباب؟") that never state absence as fact and use earlier sightings, history filtered by the asked-about object, quality-aware refusals ("the image is too dark"), OCR answers in reading order, Arabic label names (no English labels in Arabic answers) | VERIFIED (deterministic logic, 22 new tests). Arabic wording is a draft (A6) |
| Visual memory | `PostgresVisualMemory.recent()` implemented (was `NotImplementedError`). `since`/`before` time range and keyset pagination for both stores | Fake-connection round trip VERIFIED; **PostgreSQL NOT RUN** |
| Capabilities | `GET /api/v1/capabilities`: states only (no paths/keys/IDs) for decoder, detector, OCR, STT, TTS, ingestion, answer provider | VERIFIED (tests + live) |
| Dashboard | Capabilities panel; "Load older" pagination for evidence and answers (bounded cursors); text filter; image-quality %; uncertainty reason; status badge; opt-in 15 s auto-refresh only while active and the tab is visible; capabilities fetched **without** the viewer credential | Build OK; live client check OK; **no browser or screen-reader check** |

Not changed this sprint: Flutter (no rebuild needed; the 01:25:38 APK is still the latest), speech, local LLM, LiveKit, migrations, shared contracts (`api-contract.md`, `session-auth-contract.md`).

## S3. Files

**Backend added:** `app/services/vision/{decoder,onnx_yolo,factory,ingestion}.py`, `app/api/v1/{frame_ingest,capabilities}.py`, `app/schemas/frame_ingest.py`, `app/services/grounding/labels.py`; tests `test_vision_runtime.py` (31), `test_frame_ingestion_api.py` (25), `test_grounding_find_quality.py` (22), `test_visual_memory_recent.py` (4), `test_capabilities_and_runtime.py` (3), `integration/test_vision_models_real.py` (3, skipped).

**Backend modified:** `app/config.py` (FRAME_*/VISION_* settings), `app/main.py` (startup guards, wiring, conditional mount), `app/api/{deps,router}.py`, `app/api/v1/sessions.py` (`/end` deletes derived evidence), `app/core/{exceptions,handlers}.py` (413/415/422 frame errors; 503 Retry-After), `app/schemas/evidence.py` (+`latency_ms`, `issue`, `quality_issues`, `decoder`, all optional), `app/schemas/vlm.py` (+`quality_issues`), `app/services/vision/{pipeline,providers,adapters}.py`, `app/services/grounding/{intent,evidence}.py`, `app/services/vlm/grounded_provider.py`, `app/services/memory/visual_memory.py`, `app/services/storage/memory_store.py`, `app/services/sessions/cleanup.py` (`after_run` hook), `tests/test_grounding.py` (2 pinned strings updated to the new wording), `requirements.txt`, `.env.example`.

**Dashboard modified:** `src/api/client.ts`, `src/components/SessionViewer.tsx`, `src/styles.css`.

**Docs added:** `docs/frame-ingestion-contract.md`, `docs/vision-model-setup.md`.

## S4. Dependencies

| Package | Version | Why | Size |
|---|---|---|---|
| Pillow | 11.3.0 | Decode JPEG/PNG/WebP, EXIF orientation, resize: required for any real inference | ~2.6 MB wheel |
| numpy | 2.5.4 | YOLO letterbox/NMS, quality metrics, PaddleOCR input arrays | ~13 MB wheel |

Installed into `backend/.venv` only; `pip check` clean. No onnxruntime, torch, paddle, model, Docker image or service was installed or started.

## S5. Tests and checks (final run)

| Command | Result |
|---|---|
| `backend\.venv\Scripts\python.exe -m pytest -q` | **665 passed, 35 skipped, 0 failed** (start of sprint: 580 / 32) |
| Skips | 20 PostgreSQL registry · 10 LiveKit real server · 1 LiveKit clock skew · 1 visual memory on a real DB · **3 new real-model vision tests (no models)**. Skips are not passes |
| Flake | In ~15 full runs, **1 run** reported `1 failed` without an identifiable test (not reproduced in 10 further full runs or 12 loops of the new files). Unexplained: watch for it |
| `compileall`, `pip check`, `python -m app.db.migration_verifier` | OK · OK · PASS (static only) |
| `npm run build` (dashboard) | OK |
| Live loopback check (uvicorn on 127.0.0.1:8765, `FRAME_INGESTION_ENABLED=true`, `VLM_PROVIDER=grounded`; scratchpad `live_check.mts`) | **14/14 PASS**: frame 200 with request-ID echo; `unavailable` + nothing stored (no models); duplicate; 415; grounded `no_evidence`; capabilities (decoder ready, detector not configured); viewer history; client- and server-side cursor rejection; viewer cannot upload (403); end → viewer 401. Log: no tokens. Server stopped; the :8000 instance untouched |
| Flutter | Not run: no Flutter files changed |

## S6. Real-service verification

| Component | Result |
|---|---|
| Object detection / OCR inference | **NOT RUN**: no models (A1, A2) |
| Pillow decoding on generated images | Verified |
| PostgreSQL | Not run (no driver/DB) |
| LiveKit | Not run (Docker approval) |
| Local LLM | Not run (no server) |
| Samsung | Nothing new to test on the phone: the APK is unchanged. The night's §4 checklist still applies |

## S7. Next steps

1. Approve A1, then run `tests/integration/test_vision_models_real.py` and a consented real-scene photo through `POST /sessions/{id}/frames`. Measure CPU latency.
2. Decide D12 (A3). If accepted, add a Flutter frame sender behind a build flag plus a per-session opt-in, at ≤ 1 frame/s.
3. Feed `VisualMemory.search` into "find" questions so sightings older than the 20 most recent frames are reachable.
4. Path-redacting access log (session IDs in uvicorn access logs).
5. Arabic: native review of labels and templates; OCR evaluation once a model exists.

---

# Overnight Development Handoff — 2026-11-10

## Blockers first

| # | Blocker | Needed from |
|---|---|---|
| B1 | **Newest APK not installed.** The Samsung was disconnected from ADB (01:02). Build 01:25:38 must be installed and retested (§4) | User |
| B2 | No image decoder or models: Pillow/OpenCV, ultralytics/YOLO weights, PaddleOCR and models are not installed. **No real vision inference has run.** | Approval of dependencies and model files |
| B3 | No STT/TTS runtime (faster-whisper, Piper) or voices | Approval |
| B4 | No LLM running locally (Ollama not running); `local_llm` never called a model | User: start a local model server, choose the model |
| B5 | LiveKit server: Docker and image approval; 11 integration tests waiting | Approval |
| B6 | PostgreSQL: driver (P1), migrations (P2), container (P6); 21 tests skipped | Approval |
| B7 | Official roadmap / Unified Team Document absent; no "N of 74" figure possible | Team |
| B8 | Arabic answer templates need native-speaker review before use (L2) | Team |
| B9 | **Restart uvicorn to pick up tonight's backend code**: the running instance predates it. Not restarted by me | User |

## 1. Work completed

| Area | What now exists | Real-service status |
|---|---|---|
| Vision foundation | Stdlib JPEG/PNG/WebP validation (dimensions, EXIF orientation, integrity, decompression-bomb and size limits, MIME match, capture-time window); deterministic upright-and-resize plan; detector/OCR contracts that **reject** invented labels, NaN, out-of-range values and broken boxes; consent-first pipeline with per-step provenance (`ok`/`unavailable`/`failed`), no raw frames, no evidence when nothing ran; YOLO/PaddleOCR adapters (local files only, no downloads) | Contracts verified; inference **NOT VERIFIED** (B2) |
| Grounded QA | Intent classification (en/ar: scene, read, text presence, change, history, safety); freshness windows; bounded evidence; change detection; OCR injection flagging; `grounded` provider (en + draft ar); `local_llm` adapter (cited-frame verification, safety-claim filter, Arabic-script check, timeout fallback, loopback/LAN only) | Logic verified; model **NOT VERIFIED** (B4) |
| Speech | PCM WAV validation; STT/TTS ports; TTS text normalisation (sentence-boundary truncation); orchestration with microphone-consent gate, per-stage timeouts, cancellation, text answer kept if TTS fails; faster-whisper adapter | Fakes only (B3). No audio route; no mobile microphone |
| Visual memory | Migration 0004 (derived evidence only, cascades from sessions); in-memory store and PostgreSQL SQL (parameterised, session-scoped, idempotent, one transaction per frame); search with provenance; retention purge; session delete | In-memory verified; PostgreSQL **NOT VERIFIED** (B6) |
| Session hardening | **Natural expiry now closes the LiveKit room** (it was never closed before); CORS hardened (no credentials, explicit methods/headers, `*` refused outside dev) | Fakes / TestClient |
| Flutter | Stop/background/tab exit now **always attempts `end`**, even if the consent withdrawal fails; 12 new tests (backend failures, duplicate Start, leaving or backgrounding during session creation, idempotent Stop, timeout mapping, static no-logging / no-persistence / token-scope checks) | Unit tests; device test pending (B1) |
| Dashboard | Typed read-only client (viewer credential in memory, no URL/storage, timeouts, abort, error mapping) and accessible `SessionViewer` (session status and consent, recent evidence, Q&A with uncertainty, honest empty and error states) | **Live dev backend check passed**; browser and screen-reader check pending |
| Docs | `docs/implementation-audit.md`, this handoff, `.env.example` (new VLM settings) | — |

## 2. Files

**Added (backend):**
- `app/services/vision/{image_validation,preprocessing,providers,pipeline,adapters}.py`
- `app/services/grounding/{__init__,intent,evidence}.py`
- `app/services/vlm/{grounded_provider,local_llm_provider}.py`
- `app/services/speech/{__init__,audio,providers,orchestrator}.py`
- `app/services/memory/{__init__,visual_memory}.py`
- `database/migrations/0004_visual_memory.sql`
- tests: `test_vision_pipeline.py`, `test_grounding.py`, `test_speech_pipeline.py`, `test_visual_memory.py`, `test_session_expiry_rooms.py`, `test_cors_policy.py`

**Modified (backend):**
- `app/schemas/evidence.py`: optional `provenance`
- `app/schemas/vlm.py`: `ocr_status` / `detection_status`
- `app/services/vlm/factory.py`
- `app/services/questions/question_service.py`: languages per provider; `fr` → 422
- `app/config.py`: `LOCAL_LLM_*`; CORS guard
- `app/main.py`: CORS; expiry wiring
- `app/services/sessions/{registry,cleanup}.py`
- `app/services/livekit/room_control.py`
- `tests/test_migration_runner.py`: version pins include 0004
- `.env.example`

**Flutter:**
- modified: `lib/screens/camera_screen.dart` (`_closeOwnerSession`), `test/camera_screen_test.dart`
- added: `test/privacy_static_test.dart`

**Dashboard:**
- modified: `src/App.tsx`, `src/styles.css`
- added: `src/api/client.ts`, `src/components/SessionViewer.tsx`

**Not modified:** shared contracts (`session-auth-contract.md`, `api-contract.md`), `docs/status/frontend-status.md`, Android manifests, Gradle files.

## 3. Commands and results (final run, 2026-11-10 ~01:30)

| Command (directory) | Result |
|---|---|
| `.venv\Scripts\python.exe -m pytest -q` (backend) | **580 passed, 32 skipped, 0 failed**. Start of night: 435 passed, 31 skipped |
| Skips | 20 PostgreSQL registry contract · 10 LiveKit real-server · 1 LiveKit clock-skew (slow) · 1 visual memory on a real DB. **Skips are not passes.** |
| `compileall app tests`, `pip check`, `python -m app.db.migration_verifier` | OK · no broken requirements · PASS (static only, 0001–0004) |
| `flutter analyze --no-pub` / `flutter test --no-pub` | No issues · **56 passed** (start of night: 44) |
| `flutter build apk --debug --no-pub --dart-define=VIEWSENSE_API_BASE_URL=http://192.168.10.210:8000/api/v1/` | Built `frontend/mobile_flutter/build/app/outputs/flutter-apk/app-debug.apk`, **01:25:38**, SHA-256 `21ab21f780773969b2c395618c2a507b08826d85282e88b12a1853d192bee9a0`; URL and new code present in the kernel; permissions INTERNET, CAMERA, ACCESS_NETWORK_STATE |
| `npm run build` (dashboard) | OK (`tsc --noEmit` and `vite build`) |
| `node --experimental-strip-types dashboard_live_check.mts` (scratchpad) against `http://192.168.10.210:8000/api/v1/` | Viewer read OK; forged credential → `unauthorized`; another session → `forbidden`; abort → `aborted`; dead host → `network`; `/end` → 200; read after end → `unauthorized`. Both synthetic sessions ended |

## 4. Tomorrow's Samsung tests: build 01:25:38 (not yet tested)

Earlier device results were on builds 00:41 and 00:46. **They do not validate this build.**

Install (keeps app data), from the repository root. Get `<DEVICE_SERIAL>` from `adb devices`:
```powershell
& "$env:LOCALAPPDATA\Android\sdk\platform-tools\adb.exe" -s <DEVICE_SERIAL> install -r "frontend\mobile_flutter\build\app\outputs\flutter-apk\app-debug.apk"
& "$env:LOCALAPPDATA\Android\sdk\platform-tools\adb.exe" -s <DEVICE_SERIAL> logcat -v time > device_log.txt   # keep running during tests
```
Restart the backend first (B9). Keep the uvicorn terminal visible.

| # | Action | Pass when | Evidence |
|---|---|---|---|
| 1 | Camera tab with nothing ticked | Start disabled | Screenshot |
| 2 | Tick camera only → Start | One tap gives a live tall preview | Screenshot; uvicorn `POST /api/v1/sessions` **201** |
| 3 | Take a screenshot | Preview still live afterwards | Screenshot; log has no camera close |
| 4 | Stop | Consent screen, box unticked | uvicorn `PUT …/consent` **200** and `POST …/end` **200** |
| 5 | Start → Home button | Camera closes | Log `BasicClient::disconnect`; uvicorn PUT + end |
| 6 | Reopen app | Consent screen; camera **not** restarted | Screenshot; no camera open in the log |
| 7 | Start → lock screen | Camera closes; PUT + end | Log and uvicorn |
| 8 | Start → switch to the Home tab | Camera closes; PUT + end | Log and uvicorn |
| 9 | Start → Recents button | **Observe**: does the camera close? If it stays open, report it (Samsung may send `inactive` only) | Log |
| 10 | Settings → Arabic; repeat 1–2 | RTL layout; Stop at top-left of the viewfinder | Screenshot |
| 11 | TalkBack on (optional) | Consent boxes, Start and Stop are announced | Notes |
| 12 | Revoke the permission (`adb shell pm revoke com.viewsense.flutterdev android.permission.CAMERA`), then Start | Dialog appears; after Allow the preview starts **without** a second tap | Screenshot and log |

**How to report a failure:** send the step number, the phone time, a screenshot, the uvicorn lines and `device_log.txt`.

## 5. Status of the target capabilities

| Capability | Status |
|---|---|
| Camera preview (local) | PARTIAL: device-verified on earlier builds |
| Object detection / OCR | Contracts verified; inference NOT VERIFIED (B2) |
| Visual QA | Grounding verified; `grounded` templates usable (en; ar draft); no model (B4) |
| Session memory | In-memory PARTIAL; PostgreSQL NOT VERIFIED |
| Voice | Backend pipeline with fakes; mobile NOT STARTED |
| LiveKit | Backend PARTIAL; server BLOCKED; mobile publishing NOT STARTED (intentionally) |
| Dashboard | Read-only live data PARTIAL (no video by design) |

## 6. Next priorities

1. **Device tests:** run §4, then add the backend logs to `PROJECT_STATUS.md`. Afterwards M1-03 and M1-04 can be re-assessed.
2. **Approvals:** Pillow (decoder) plus one detector and one OCR model, so B2 can be closed with an opt-in real-inference test on consented, non-private fixtures.
3. **LiveKit server** run (B5), then the protected frame sampler (D12) → pipeline → visual memory.
4. **psycopg** adapter for `SqlConnection` and `PostgresSessionRegistry`, then apply 0001–0004 to a disposable database (B6).
5. **Local LLM:** start one on the laptop and run `VLM_PROVIDER=local_llm` against the grounded tests' scenarios.

## 7. Safety confirmation

- `MEDIA_STREAMING_ENABLED=false` (default, re-checked); `LIVEKIT_ROOM_CONTROL=none`; `VLM_PROVIDER=mock` by default.
- No microphone permission and no recording, capture, upload or streaming code was added. No LiveKit publishing.
- No dependency was installed, no Docker was started, no image or model was downloaded, and no database was touched.
- No `git clean`, reset, branch switch, commit or push. Snapshots of the untracked work: scratchpad `snapshots/repo_worktree_20261110_0105.tgz` and `mobile_flutter_src_backup.tgz`.
- Tokens were never printed. The live check created two synthetic sessions (no media) and ended both.
