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
| Speech: WAV validation, STT/TTS ports, TTS normalisation, orchestration | `services/speech/*` | `test_speech_pipeline.py` (27) | PARTIAL | Fakes only; faster-whisper/Piper not installed; no audio route |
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
| M3-02 OCR | PARTIAL / **NOT VERIFIED** | Reading order (incl. RTL rows), PaddleOCR 2.x/3.x parsing | paddle runtime + models (A2); Arabic evaluation |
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
| M3-02 detector/OCR adapters | PARTIAL / NOT VERIFIED | Real adapter code under fake runtimes; reason codes; reload cooldown | Models (approval) |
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
| `SESSION_REGISTRY_BACKEND=postgres` | **Still refused** at app startup (unchanged) |
| Default in-memory app | **Unchanged** |
