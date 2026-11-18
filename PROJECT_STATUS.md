# ViewSense Project Status

> **Note (2026-11-18):** This file is a **historical audit** from 2026-11-09 and is no longer
> maintained. Statements such as "course brief missing" or "capabilities unknown" describe that
> date only. The current tracker is [`docs/CORE_MVP_EXECUTION_STATUS.md`](docs/CORE_MVP_EXECUTION_STATUS.md).
> The body below is unchanged.

**Audit date:** 2026-11-09 (Asia/Beirut)  
**Audited branch:** `feature/mobile-dashboard` at `6a60af1`  
**Purpose:** Evidence-based baseline before further application development
**Last updated:** 2026-11-09 (backend session-auth increment, §16; other sections keep their original baseline evidence unless marked *updated*)  
**Allowed status values:** `VERIFIED COMPLETE`, `PARTIAL`, `NOT STARTED`, `BLOCKED`, `NOT VERIFIED`

## 1. Source and scope limitations

The following available sources were inspected:

- `AGENTS.md`
- root and component README files
- `docs/api-contract.md` (draft v0.1.0)
- `docs/member-3-week-1-progress-summary.md`
- `docs/vlm-adapter-design.md`
- application code, tests, configuration, Git refs, and working-tree state

The following named authoritative sources are **not present in the worktree or any currently available local/remote Git ref**:

- the university brief, *Multimedia Database and Image Processing 2026–2027*
- `Multimedia_AI_Assistant_Unified_Team_Document_v2`
- the canonical 74-task development implementation plan — **recoverable** as of 2026-11-10 on branch `feature/continue-real-ai-integration` at `docs/architecture/development-implementation-plan.md` (v0.3.0; was not on merged `develop` before this recovery)
- the official list and exact descriptions of the 35 capabilities
- the referenced `docs/project-planning/` directory

An exact-title public web search did not locate a reliable copy of those private/course documents. Therefore this file does not invent their contents, schedule, owners, capability descriptions, or missing task descriptions. The original documents are required before a canonical 35-capability or 74-task completion percentage can be calculated.

There is also a documented architecture conflict. `AGENTS.md` still names React Native/Expo as the mobile architecture, while the current approved requirement says Flutter/Dart only at `frontend/mobile_flutter`. This audit follows the newer explicit requirement: `frontend/mobile` is preserved as legacy and is not the implementation target.

## 2. Executive assessment

**Overall status: PARTIAL — foundation/prototype stage, not an end-to-end multimedia assistant.**

The repository has a well-tested FastAPI/mock domain foundation, an accessible Flutter shell, and an accessible React dashboard shell. It does not yet implement the mandatory phone-to-stream-to-vision-to-grounded-answer-to-speech-to-dashboard workflow.

The largest gaps are not presentation work. They are the trust and data path:

1. consent and authorized session lifecycle are implemented in-memory only (*updated*, §16), pending contract approval and persistence;
2. no protected frame ingestion;
3. no self-hosted LiveKit runtime or Flutter LiveKit client;
4. no real OpenCV/YOLO/PaddleOCR/OpenCLIP processing;
5. no PostgreSQL/pgvector schema or persistence;
6. no real local/LAN VLM, faster-whisper STT, or Piper TTS;
7. no retention/deletion controls;
8. no dashboard integration.

*Updated:* the backend now requires a session-bound bearer credential on questions, frame/history reads, and LiveKit token requests. LiveKit room and identity are server-derived, and grants are tied to role and consent. Media streaming is disabled by default (`MEDIA_STREAMING_ENABLED=false`). There is still no protected ingestion, no persistence and no retention control, and the contract is not yet approved. These routes must therefore still **not** be used for real user media (§16).

## 3. Repository and preservation state

| Item | Status | Evidence / consequence |
|---|---|---|
| Current branch | PARTIAL | `feature/mobile-dashboard` is one commit ahead of `origin/feature/mobile-dashboard`. |
| Working tree | PARTIAL | Numerous modified/untracked legacy Expo files exist. They were not changed, deleted, reset, committed, or stashed by this audit. |
| Flutter source | PARTIAL | The entire `frontend/mobile_flutter/` tree is untracked. It builds and tests, but Git does not currently protect it. |
| Legacy Expo preservation | VERIFIED COMPLETE | `frontend/mobile` remains present; no destructive operation was performed. |
| Secret/media hygiene | PARTIAL | `.env*`, media, and model-weight patterns are ignored; no large tracked model/media files were found. Test-only LiveKit credentials are tracked in tests and clearly synthetic. |
| Local environment files | NOT VERIFIED | Root `.env` and dashboard `.env.local` are absent. Ignored legacy mobile `.env.local` exists; its API URL is set, but its value was not recorded. |

## 4. Verified completed work

These items are complete only within the stated, narrow scope:

- FastAPI application startup, health schema, centralized error shapes, CORS wiring, and OpenAPI registration.
- Live HTTP `GET /api/v1/health` returned `200` with service version `0.1.0` on 2026-11-09.
- Pydantic evidence, question, history, frame, LiveKit, and uncertainty schemas with UUID-v4 and UTC validation.
- Session-keyed in-memory frame/history store with deterministic ordering and cursor pagination.
- Mock vision and mock rule-based VLM adapters with uncertainty output and no navigation-safety claim in tested responses.
- Real LiveKit JWT construction in isolated tests when credentials are provided; unconfigured mode returns `503`.
- Flutter application shell with Home, Camera, History, and Settings navigation.
- Flutter English/Arabic localization, RTL switching, semantic headings, labelled controls, contrast/tap-target tests, and 200% text layout tests.
- React/Vite/TypeScript dashboard shell, skip link, responsive empty state, and production build.
- Flutter debug APK compilation for version `0.1.0+1`.

## 5. Partially implemented functionality

| Area | Status | Current evidence | What prevents completion |
|---|---|---|---|
| FastAPI question flow | PARTIAL | `POST /api/v1/questions` retrieves in-memory evidence, calls `MockVlmProvider`, returns uncertainty, and stores history. *Updated:* owner credential required for the same session. | Mock-only, English-only, no idempotency, persistence, ranked retrieval, or real model. |
| Frame/history reads | PARTIAL | `GET /api/v1/frames` and `/history` paginate session-keyed memory. *Updated:* owner/viewer credential for the same session required. | No durable storage or real ingestion path. |
| Session isolation | PARTIAL | *Updated:* authenticated principal bound to one session and role; cross-session access returns 403 (tested on every session route). | In-memory only; no database policy; contract approval pending. |
| LiveKit token service | PARTIAL | *Updated:* credential required; room and identity server-derived; owner→publisher and viewer→viewer only; camera + live-stream consent required; microphone source only with consent; TTL capped by credential lifetime; disabled by default behind `MEDIA_STREAMING_ENABLED`. | No server-side participant removal on withdrawal/end (D6); no self-hosted runtime or clients. |
| Uncertainty handling | PARTIAL | Mock provider returns low/medium/high and evidence references. | No real-model calibration, confidence fusion, policy tests across real OCR/detection/VLM failures, or spoken Flutter presentation. |
| Flutter mobile | PARTIAL | Accessible localized shell and navigation pass tests/build. | Camera, permissions, network, sessions, LiveKit, question API, history API, STT, and TTS are honest placeholders. |
| Dashboard | PARTIAL | Accessible responsive shell builds. | No API client, authentication, LiveKit viewer, session selection, timeline, evidence, history, or tests. |
| API contract | PARTIAL | Detailed draft shapes exist. *Updated:* security addendum `docs/session-auth-contract.md` (0.2.0-proposed) is linked from the header. | Both documents are unapproved drafts; unresolved TBDs and the LiveKit Cloud wording remain. |

## 6. Missing functionality

- Flutter camera permission and preview
- explicit informed consent before camera/microphone/stream/media persistence
- durable (PostgreSQL) session creation, ownership, expiry, and revocation — *updated:* in-memory version implemented (§16)
- Flutter networking and backend health/status
- Flutter LiveKit/WebRTC publisher
- self-hosted LiveKit configuration and running service
- backend LiveKit video consumer/frame sampler
- protected frame ingestion endpoint or worker interface
- OpenCV quality/orientation/preprocessing pipeline
- approved YOLO/YOLOX detector
- PaddleOCR
- OpenCLIP embeddings and retrieval
- PostgreSQL schema, pgvector extension, migrations, seeds, and repository implementation
- encrypted/private media storage policy
- retention TTL, purge job, deletion endpoint, and deletion audit evidence
- real local/LAN VLM adapter sized for an 8 GB laptop
- faster-whisper STT integration
- Piper TTS integration
- Flutter questions/answers/history UI connected to the API
- dashboard session, stream, evidence, question, and history views
- end-to-end and failure-path integration tests
- performance/resource measurements on the reference 8 GB laptop

## 7. Broken or blocked functionality

| Item | Status | Evidence / blocker |
|---|---|---|
| Canonical roadmap accounting | BLOCKED | Canonical 74-task plan is absent; task numbers/descriptions cannot be reconstructed safely. |
| Official capability accounting | BLOCKED | Official 35 descriptions are absent; capability-to-code mapping cannot be assigned. |
| PostgreSQL/pgvector runtime | BLOCKED | No compose/config/schema exists, and Docker Desktop's Linux daemon is not running. |
| LiveKit runtime | BLOCKED | No repository configuration/service exists, root `.env` is absent, and Docker daemon is unavailable. |
| Real CV/AI evaluation | BLOCKED | Implementations and approved model artifacts/configuration do not exist. |
| Physical Flutter launch in this audit | NOT VERIFIED | Samsung A51 (`SM-A515F`) is connected and package `com.viewsense.flutterdev` version `0.1.0` is installed, but this audit did not launch or interact with the app. |
| Legacy Expo test suite | PARTIAL | TypeScript passed; Jest: 49 passed, 1 failed. Failure: Arabic navigation test cannot find role `tablist`; React `act(...)` warnings also occur. Legacy code is preserved and not the current target. |

## 8. Official 35-capability ledger

The official descriptions are unavailable. The numbered rows below reserve all 35 positions without assigning guessed names or code. They are **not a replacement for the official list**.

| Official position | Official description | Status | Supporting evidence | Dependency / next action |
|---:|---|---|---|---|
| 1 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply unified team document or official capability list |
| 2 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 3 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 4 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 5 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 6 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 7 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 8 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 9 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 10 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 11 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 12 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 13 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 14 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 15 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 16 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 17 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 18 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 19 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 20 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 21 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 22 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 23 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 24 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 25 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 26 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 27 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 28 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 29 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 30 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 31 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 32 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 33 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 34 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |
| 35 | Unavailable — do not infer | NOT VERIFIED | No authoritative source in repo/refs | Supply source |

## 9. Evidence-based implementation capability matrix

This is an audit aid derived from the explicit requirements in the current request and repository. It is not labelled as the missing official 35-capability list.

| Capability area | Status | Evidence |
|---|---|---|
| Flutter app shell | VERIFIED COMPLETE | `frontend/mobile_flutter/lib/app.dart`; analyze/tests/build pass |
| Flutter tab navigation | VERIFIED COMPLETE | `navigation/app_shell.dart`; navigation and accessibility tests pass |
| English/Arabic UI and RTL | VERIFIED COMPLETE | ARB/localization files; localization tests pass |
| Mobile accessibility foundation | VERIFIED COMPLETE | semantic/tap-target/contrast/200%-text tests pass |
| Language setting | PARTIAL | session-only UI selection; not persisted and not connected to AI/STT/TTS |
| Mobile backend health/network | NOT STARTED | Flutter manifest has no main INTERNET permission; settings says unavailable |
| Camera permission | NOT STARTED | no plugin/permission; configuration test asserts absence |
| Local camera preview | NOT STARTED | honest placeholder only |
| Mobile consent | NOT STARTED | no consent state or policy |
| Mobile session lifecycle | NOT STARTED | no session model/API/client |
| Mobile LiveKit publisher | NOT STARTED | no Flutter LiveKit dependency/integration |
| Mobile question submission | NOT STARTED | no Flutter HTTP client/question API |
| Mobile history | NOT STARTED | placeholder only |
| faster-whisper speech input | NOT STARTED | no implementation/dependency |
| Piper speech output | NOT STARTED | no implementation/dependency |
| Dashboard shell | VERIFIED COMPLETE | React/Vite build passes; accessible static shell |
| Dashboard live viewer | NOT STARTED | no LiveKit dependency or code |
| Dashboard evidence/history | NOT STARTED | static empty state only |
| Backend health | VERIFIED COMPLETE | live 200 response and tests |
| Backend schemas/error contract | VERIFIED COMPLETE | Pydantic validation and error tests |
| Backend question orchestration | PARTIAL | mock/in-memory only |
| Explicit uncertainty | PARTIAL | mock behavior tested; real calibration absent |
| Backend frame/history reads | PARTIAL | in-memory reads; *updated:* session-authorized |
| Session authorization | PARTIAL | *Updated:* in-memory session bearer auth on all session routes; OpenAPI `SessionBearer`; tests pass; contract approval and persistence pending (§16) |
| Consent enforcement | PARTIAL | *Updated:* per-media consent recorded at session start, replaceable by owner, enforced for LiveKit grants; `media_persistence=true` rejected; not durable |
| Protected frame ingestion | NOT STARTED | contract route is absent |
| LiveKit token generation | PARTIAL | *Updated:* authorized and bound to session/role/consent; streaming gate off by default; no runtime |
| Self-hosted LiveKit | NOT STARTED | no config/service; runtime unavailable |
| OpenCV processing | NOT STARTED | no implementation/dependency |
| YOLO/YOLOX detection | NOT STARTED | mock detection only |
| PaddleOCR | NOT STARTED | mock OCR only |
| OpenCLIP retrieval | NOT STARTED | schema field only; no ranking/embeddings |
| Real local/LAN VLM | NOT STARTED | factory accepts `mock` only |
| PostgreSQL/pgvector | NOT STARTED | *Updated:* additive migration `0001_session_consent_auth.sql` drafted; passes static guard and dry-run verifier; **not executed** on PostgreSQL; no PostgreSQL registry code; pgvector not started (§17) |
| Retention/deletion | PARTIAL | *Updated:* in-memory session-metadata purge and content-free, bounded audit events are implemented, and run **automatically** (§18). Retention values are provisional and unapproved; there is no frames/history purge (D9), deletion API or durable audit |
| End-to-end workflow | NOT STARTED | no connected media/data/speech/dashboard path |

## 10. Roadmap task ledger (only exact IDs/descriptions recoverable locally)

The canonical task positions 1–74 cannot be mapped from the available files. The table below records every task ID found locally with enough accompanying wording to avoid inventing a description. IDs absent from the repository are intentionally not fabricated.

| Task ID | Recoverable description | Status | Supporting code evidence | Test evidence | Dependencies | Next action |
|---|---|---|---|---|---|---|
| M1-01 | Connection screen / backend health | PARTIAL | Implemented in legacy Expo only; Flutter settings is a placeholder | Legacy typecheck passes; Flutter tests assert unavailable connection | Flutter networking + INTERNET permission | Implement typed Flutter health client after session/security foundation decision |
| M1-02 | Mobile navigation | VERIFIED COMPLETE | Flutter `AppShell` has Home/Camera/History/Settings | Flutter navigation, localization, accessibility tests pass | None for shell scope | Keep tests as functional screens replace placeholders |
| M1-03 | Camera permission | NOT STARTED | Flutter main manifest intentionally has no CAMERA permission | Flutter config test verifies absence | Consent design + approved Flutter camera plugin | Add explicit user-triggered permission flow; never auto-start |
| M1-04 | Local camera preview | NOT STARTED | Flutter Camera screen is a placeholder | Placeholder/navigation tests only | M1-03 | Add non-recording preview with lifecycle cleanup and device tests |
| M1-06 | Device speech input | NOT STARTED | Exists only in legacy Expo; Flutter has no microphone/STT | Legacy tests are not proof of required Flutter/faster-whisper implementation | Consent, audio session policy, faster-whisper endpoint/runtime | Implement in Flutter only after authorized session flow |
| M2-09 | Retrieval / CLIP ranking referenced by VLM design | NOT STARTED | `clip_embedding_id`/`relevance_score` are schema fields only | No real retrieval tests | PostgreSQL+pgvector, OpenCLIP, real frames | Define migration and session-authorized retrieval after protected ingestion |
| M3-01 | Backend foundation: FastAPI, health, CORS, handlers, contract/config | VERIFIED COMPLETE | FastAPI app and `/health` implemented | 43-test backend suite passes; live health 200 | Contract approval for production | Keep scope narrow; harden debug/config separately |
| M3-02 | Schemas/storage/mock vision plus VLM adapter/mock provider | PARTIAL | Interfaces and mocks exist | Schema/store/mock vision/mock VLM tests pass | M2 real pipeline and approved local/LAN VLM | Preserve ports; replace mocks incrementally with real adapters |
| M3-03 | LiveKit token service (documented as partial) | PARTIAL | *Updated:* `/livekit/token` is session-authorized and binds room/identity/role/consent; gated by `MEDIA_STREAMING_ENABLED` | Token/grant/binding tests pass; no runtime test | Contract approval, D6, self-hosted LiveKit | Runtime integration after approval; server-side participant removal |
| M3-04 | Questions, frames, and history APIs | PARTIAL | All three routes registered over `MemoryStore`; *updated:* session-authorized | API and cross-session tests pass | Persistence, ingestion, contract approval | PostgreSQL session persistence and retention (§16) |
| M3-05 | Real VLM provider and multilingual answers | NOT STARTED | Factory rejects every provider except mock | Unknown provider rejection test only | Approved 8 GB-suitable local/LAN model + real evidence | Benchmark/select model only after official source/model decision is supplied |
| M3-07 | End-to-end metrics | NOT STARTED | No metrics/telemetry implementation | No measured E2E results | Completed E2E path | Define privacy-safe latency/error/uncertainty metrics after workflow exists |

Additional documented but unnumbered work includes a LiveKit consumer skeleton, optional protected `/frames/process`, PostgreSQL store, real VLM, and end-to-end hardening. It is not assigned canonical task numbers here.

## 11. Optional bonus work

**Status: NOT VERIFIED.** No authoritative bonus-feature list is present. No existing feature is classified as an official bonus, and no bonus work should displace mandatory consent, authorization, ingestion, retention, and end-to-end tasks.

## 12. STAR work

**Status: NOT VERIFIED.** The available sources do not define the STAR section or its criteria. Do not infer the acronym, requirements, scoring, or completion state. Supply the official document before tracking or implementing STAR items.

## 13. Security, privacy, accessibility, and integration findings

### Critical/high priority

1. ~~**Unauthenticated LiveKit token minting**~~ — *addressed in code (§16), pending approval:* a credential is required, room and identity are server-derived, and issuance is disabled by default.
2. ~~**No authorized session boundary**~~ — *addressed in code (§16), pending approval:* session-bound credentials; cross-session access returns 403.
3. **No durable consent enforcement:** *partially addressed (§16):* consent is recorded and enforced for LiveKit grants, but in memory only and with no server-side LiveKit removal on withdrawal (D6).
4. **No protected ingestion:** the contract warns `/frames/process` must not be public without auth, and the implementation correctly omits it, but there is no alternative live ingestion path.
5. **No retention/deletion:** real user media must not be persisted until TTL/deletion semantics and tests exist.
6. ~~**Unknown-session contract mismatch**~~ — *addressed in enforced mode (§16):* a question requires a credential for an existing session (401/403). Legacy dev-only mode retains the old behaviour.

### Medium priority

- ~~OpenAPI exposes no security schemes.~~ *Updated:* `SessionBearer` declared.
- *Updated (§18):* `POST /sessions` now has an in-process per-client rate limit (429) and an active-session cap (503). Its effectiveness depends on the uvicorn proxy-header launch configuration (D14). Replay/idempotency enforcement is still absent. Session credential revocation exists (`POST /sessions/{id}/end`).
- `client_request_id` is validated but not used for idempotency.
- ~~LiveKit `participant_identity` is only length-validated.~~ *Updated:* server-derived; mismatches rejected.
- Root `APP_DEBUG` defaults to true and must be environment-hardened before non-development use.
- The API contract is draft/stale and still mentions LiveKit Cloud as an option, conflicting with the current self-hosted requirement.
- Flutter Gradle is configured for `-Xmx8G` plus `4G` metaspace, unsuitable as a default for the stated 8 GB reference laptop.
- Dashboard has no automated UI/accessibility test suite; build success does not prove behavior at zoom, keyboard focus, or screen readers.
- Existing legacy Expo speech may use a system/remote recognizer; it is not evidence of the required faster-whisper/Piper path.

### Positive controls already present

- No face-recognition implementation was found.
- Tested mock answers avoid claiming a route/environment is safe.
- Flutter placeholders honestly state that camera/network/history features are inactive.
- Secrets, local media, and common model-weight formats are ignored.
- Flutter accessibility checks cover labels, touch targets, contrast, headings, RTL, and large text.

## 14. Automated checks run on 2026-11-09 (baseline audit; see §16.3 for the session-auth increment)

| Check | Exact result |
|---|---|
| Backend `pytest -q` | **43 passed, 0 failed**, 1 Starlette/anyio deprecation warning, 0.45 s |
| Backend `pip check` | **No broken requirements found** |
| Live FastAPI health | **HTTP 200**, expected `0.1.0` JSON |
| Live OpenAPI inspection | Five paths registered; **no security schemes** |
| Flutter `analyze` | **No issues found**, 2.1 s |
| Flutter `test` | **21 passed, 0 failed** |
| Flutter debug APK build | **Passed**, `build/app/outputs/flutter-apk/app-debug.apk`, Gradle 106.9 s |
| Android device discovery | Samsung A51 `SM-A515F` connected; app package version `0.1.0` installed |
| Dashboard `typecheck` | **Passed** |
| Dashboard production build | **Passed**, Vite 8.3.6, 16 modules transformed |
| Legacy Expo `typecheck` | **Passed** |
| Legacy Expo Jest | **49 passed, 1 failed** across 8 suites; Arabic `tablist` assertion failure plus `act(...)` warnings |
| Docker | Client 29.5.3 installed; **daemon connection failed**, so containers/services are not verified |
| Tracked-file hygiene | No tracked model weights/private media and no tracked file over 5 MB found |

## 15. Priority recommendation and next mandatory increment

Before implementing any real media persistence or streaming, recover the official capability/task documents and approve the session/security decisions. The next small implementation increment should then be:

**Authorized session and consent foundation, with no media persistence yet.** *Updated:* implemented in-memory and automatically verified; contract approval pending (§16).

Minimum acceptance criteria:

1. an explicit session lifecycle and ownership/authorization mechanism;
2. recorded consent state scoped to session and media type;
3. server-side authorization checks for LiveKit token issuance;
4. derived, non-caller-selectable room and identity grants;
5. expiry/revocation behavior;
6. tests proving cross-session denial, missing/expired consent denial, and publisher/viewer role limits;
7. no raw frame storage and no claim of navigation safety.

After that, implement the Flutter camera permission/local preview, then self-hosted LiveKit publishing/consumption, protected frame sampling, real vision evidence, retrieval/VLM, speech, and dashboard consumption in that order.

## 16. Backend session-authentication increment (2026-11-09)

Contract: `docs/session-auth-contract.md` (0.2.0-proposed, rev 2). Next-increment plan: `docs/session-persistence-retention-plan.md`. Frontend status is tracked separately by Codex in `docs/status/frontend-status.md`; this section does not change it.

### 16.1 Implementation

| Item | Status | Evidence |
|---|---|---|
| Session lifecycle: create, status, end/revoke, expiry | VERIFIED COMPLETE (in-memory scope) | `backend/app/services/sessions/registry.py`, `backend/app/api/v1/sessions.py` |
| Per-media consent record and replacement (grant/withdraw) | VERIFIED COMPLETE (in-memory scope) | `backend/app/schemas/sessions.py`; `media_persistence=true` → 422 |
| Hashed opaque bearer credentials; owner/viewer roles; viewer-grant limit | VERIFIED COMPLETE (in-memory scope) | SHA-256 stored only; `backend/app/api/auth.py` |
| Session binding of `/questions`, `/frames`, `/history`, `/livekit/token` | VERIFIED COMPLETE (in-memory scope) | 401 missing/invalid, 403 cross-session/role |
| LiveKit room/identity derivation, role/consent grants, TTL cap | VERIFIED COMPLETE (token issuance only) | `backend/app/services/livekit/token.py`; no LiveKit runtime |
| `SESSION_AUTH_MODE=legacy` hardening | VERIFIED COMPLETE | Requires `APP_ENV=development/test` **and** an explicit ack that is absent from `.env.example`, **and** streaming off. Re-checked per request. Never issues LiveKit tokens. |
| Media streaming gate `MEDIA_STREAMING_ENABLED` (default false; refused outside dev/test and with legacy) | VERIFIED COMPLETE | `503 streaming_disabled` |
| Frame ingestion | NOT STARTED (deliberately absent) | No `/frames/process`, and no write route under `/frames` (tested) |
| Durable persistence (PostgreSQL) | NOT STARTED | Migration `database/migrations/0001_session_consent_auth.sql` drafted only |
| Retention purge, deletion audit | NOT STARTED | Planned in `docs/session-persistence-retention-plan.md` |
| Server-side LiveKit participant removal on withdrawal/end (D6) | BLOCKED | Needs the self-hosted LiveKit runtime |

### 16.2 Contract approval

| Item | Status | Notes |
|---|---|---|
| Session-auth contract D1–D13 | BLOCKED (awaiting team approval) | Clients may develop against it but must not release on it or use it with real users or media |
| Frontend integration changes F1–F9 | BLOCKED (awaiting approval); integration NOT STARTED | `docs/session-auth-contract.md` §4.1: server-generated `session_id`, bearer header, consent payload, viewer-grant pairing (D2), new error codes, `streaming_disabled` state |
| Persistence/retention decisions P1–P5, R1–R4 | BLOCKED (awaiting approval) | Includes `psycopg[binary]` dependency approval (not installed) |

### 16.3 Automated verification (2026-11-09)

| Check | Exact result |
|---|---|
| Backend `pytest -q` | **159 passed, 0 failed**, 1 Starlette/anyio deprecation warning |
| Composition | 34 original tests unchanged; 9 original LiveKit tests (2 files) migrated to authenticated equivalents (v0.1 custom-room acceptance became a 403 rejection); 116 new (`test_session_auth.py` 110, `test_migrations_static.py` 5, legacy-LiveKit refusal 1) |
| Backend `pip check` | No broken requirements found; no dependencies added |
| Live uvicorn smoke | `POST /sessions` 201; unauthenticated history 401; owner question 200; cross-session history 403; authorized LiveKit request `503 streaming_disabled`; `POST /frames/process` 404; OpenAPI `SessionBearer` present |
| Startup guards (live import) | Legacy + production → refused; legacy without ack → refused; streaming + production → refused |
| Migration 0001 on PostgreSQL | **NOT VERIFIED** — no PostgreSQL runtime (Docker daemon down; no local `psql`) |
| Flutter / dashboard / Expo | Not re-run; not modified by this increment |

### 16.4 Blockers

1. Team approval of the session-auth contract (D1–D13) and of the frontend changes (F1–F9).
2. PostgreSQL runtime unavailable for migration and integration verification.
3. `psycopg[binary]` dependency approval (P1); migration runner decision (P2); retention values (R1–R3, with Member 2).
4. Self-hosted LiveKit runtime (blocks D6 and any streaming enablement).
5. Official roadmap and capability documents are still missing (§1).

### 16.5 Next mandatory backend task

**PostgreSQL session persistence with metadata-only retention controls:** `PostgresSessionRegistry` behind `SESSION_REGISTRY_BACKEND`, migration runner for `0001`, retention purge with audit evidence, and both registries passing the same behaviour suite. Start it once blocker 2 and P1 are resolved. Until then, real media ingestion and streaming stay disabled. *Updated:* the database-independent groundwork is done (§17).

## 17. PostgreSQL persistence foundation (2026-11-09)

Plan with exact pending choices: `docs/session-persistence-retention-plan.md` rev 2. **PostgreSQL persistence is NOT implemented and NOT verified.**

### 17.1 Infrastructure (read-only check)

| Item | Status | Evidence |
|---|---|---|
| Docker Desktop | BLOCKED | Installed (CLI 29.5.3), service Stopped (Manual), WSL `docker-desktop` Stopped. Not started: user decision P6. |
| Disk | PARTIAL | C: has 6.0 GB free. Provisioning is possible but tight; freeing ≥ 15 GB is recommended. No Docker volumes or databases were touched. |
| Port 5432 / native PostgreSQL | VERIFIED COMPLETE (check only) | Port free; no native install |

### 17.2 Implementation

| Item | Status | Evidence |
|---|---|---|
| Registry retention purge + audit events (memory) | VERIFIED COMPLETE (in-memory scope) | `registry.py` `purge_expired`, `RetentionAuditEvent`. Retention period is a required argument; not scheduled. |
| Backend selector (`memory` default, `postgres` fails closed) | VERIFIED COMPLETE | `backend/app/services/sessions/factory.py` |
| Backend-independent registry contract suite | VERIFIED COMPLETE for memory; postgres NOT VERIFIED | 21 passed, 17 skipped (postgres) |
| Dry-run migration verifier (`python -m app.db.migration_verifier`) | VERIFIED COMPLETE (static scope) | 0001 → PASS; no DB contact |
| PostgreSQL registry, migration runner, schedule | NOT STARTED | Pending P1, P2, P3, P6 |
| Migration 0001 on real PostgreSQL | NOT VERIFIED | Gates in plan §6 |

### 17.3 Automated verification

| Check | Exact result |
|---|---|
| After increment 1 (retention + selector + contract suite) | 180 passed, 17 skipped |
| After increment 2 (dry-run verifier) | **229 passed, 17 skipped, 0 failed**, 1 Starlette/anyio deprecation warning |
| Skip reason (all 17) | `PostgreSQL registry not implemented; pending P1/P2 approval and a real PostgreSQL instance (TEST_DATABASE_URL).` |
| `pip check` | No broken requirements found; no dependencies added |
| Dry-run verifier on 0001 | PASS: 4 tables + `schema_migrations`, 4 indexes, version record; sha256 `a6f4efdb…bae30` |

### 17.4 Pending approvals

P1 driver, P2 migration approach (+ F1 checksum column), P3 retention R1/R1b/R2/R3/R5, P4 Member 2 schema review, P5 contract D1–D13, P6 provisioning method. Details are in plan §4.

### 17.5 Next mandatory backend task

After P1, P2 and P6 are approved and PostgreSQL is provisioned:
1. Implement `PostgresSessionRegistry` and the migration runner.
2. Apply 0001 twice.
3. Un-skip and pass the 17 `postgres` contract tests, then meet the remaining plan §6 gates.

## 18. Abuse protection and automatic cleanup (2026-11-09)

Contract: `docs/session-auth-contract.md` rev 3 (§2.7, §2.8, F10–F12, D8/D14/D15). Plan: `docs/session-persistence-retention-plan.md` rev 3. Media streaming and frame ingestion remain disabled. No Docker, PostgreSQL or frontend changes.

### 18.1 Implementation

| Item | Status | Evidence |
|---|---|---|
| Per-client sliding-window rate limit on `POST /sessions` (429 + Retry-After) | VERIFIED COMPLETE (in-process scope) | `backend/app/services/sessions/rate_limit.py`; provisional 10 per 60 s; bounded key tracking |
| Global active-session cap (503 `session_capacity_reached`) | VERIFIED COMPLETE (in-memory scope) | `registry.py`; provisional 500 |
| Bounded in-memory audit log | VERIFIED COMPLETE | `MAX_AUDIT_EVENTS=10000`; dropped events counted |
| Automatic expiration cleanup (metadata only) | VERIFIED COMPLETE (in-memory scope) | `backend/app/services/sessions/cleanup.py`, started and stopped in the app lifespan; provisional every 300 s with retention 3600 s; never touches frames/history/media |
| Proxy-header trust (D14) | PARTIAL | A live test found that uvicorn's default `--proxy-headers` lets trusted peers (default 127.0.0.1) choose the rate-limit key through `X-Forwarded-For`. `--no-proxy-headers` removes the bypass (verified). This is a documented launch requirement that the app cannot enforce. |
| Contract approval of 429/503 codes and cleanup behaviour (F10–F12) | BLOCKED (awaiting approval) | Contract §4.1 |

### 18.2 Automated verification

| Check | Exact result |
|---|---|
| Baseline before this increment | 229 passed, 17 skipped |
| After rate limit + cap + bounded audit | 255 passed, 17 skipped |
| After automatic cleanup | 277 passed, 17 skipped |
| After proxy-header regression tests | **279 passed, 17 skipped, 0 failed**, 1 Starlette/anyio deprecation warning |
| Skips | All 17 are the `postgres` registry-contract placeholders (not evidence) |
| Live uvicorn (default flags) | 10 × 201 then 429 `rate_limited`, `Retry-After: 57`; a spoofed `X-Forwarded-For` from localhost **bypassed** the limit (201) |
| Live uvicorn `--no-proxy-headers` | After the limit, spoofed `X-Forwarded-For` requests → 429, 429, 429 |
| `pip check` | No broken requirements; no dependencies added |

### 18.3 PostgreSQL readiness (read-only reassessment)

C: measured 18.3 GB free (the user reported 15.8 GB). Docker Desktop is still stopped; port 5432 is free. The disk now meets the proposed 10 GB minimum; the expected new storage is ~0.5–0.7 GB (budget 1.5 GB). Provisioning is **BLOCKED only on user approval** (P6), plus P1/P2 for code. Plan §2.2 and §10 have the details.

### 18.4 Remaining blockers

1. Team approval: contract D1–D16 (D16 = credential refresh, which the frontend status requests and the contract does not provide) and F1–F12; retention values R1–R5; provisional abuse-protection defaults (D8, D15).
2. User approval to start Docker Desktop and create the PostgreSQL container and volume (P6); driver (P1) and migration approach (P2).
3. Deployment owner must apply the proxy-header launch requirement (D14).
4. Self-hosted LiveKit runtime (D6) before any streaming.
5. Official roadmap/capability documents still missing (§1).

## 19. Frontend compatibility review and security hardening (2026-11-09)

Contract `docs/session-auth-contract.md` rev 4 (§2.7.1, §2.9, §4.2, D17–D19); plan rev 4 (§11). Request/response shapes are unchanged. Media streaming and frame ingestion remain disabled. Docker was not started, nothing was installed, and no Flutter, dashboard or Expo files were modified.

### 19.1 Implementation versus verification

| Item | Implemented | Independently verified |
|---|---|---|
| Flutter ↔ backend session contract (create, consent, end, 401/403/429/503) | Backend unchanged; conformance tests replay Flutter's requests | VERIFIED COMPLETE at HTTP level (13 backend tests). Flutter code read-only; Flutter tests not re-run by Claude. |
| Stored-session memory bound (fixes unbounded growth from create → end loops) | VERIFIED COMPLETE (in-memory scope) | Unit + HTTP tests |
| LiveKit room-control seam (end / consent withdrawal) | PARTIAL: no-op default only | Seam tested with fakes. **No real LiveKit call; D6 open.** |
| Restart invalidates credentials (401) | Documented limitation | Test |
| Consent-withdrawal scope | Current policy pinned by test | Policy decision D17 |
| Migration runner core + proposed 0002 | PARTIAL | Fake-connection tests; **not executed on PostgreSQL** |
| PostgreSQL persistence | NOT STARTED (adapter/registry) | NOT VERIFIED |

### 19.2 Automated verification

| Check | Exact result |
|---|---|
| Baseline | 279 passed, 17 skipped |
| + Flutter conformance tests | 292 passed, 17 skipped |
| + stored bound, room seam, review tests | 314 passed, 17 skipped |
| + 0002 migration (static guard parametrization) | 317 passed, 17 skipped |
| + migration runner tests | **332 passed, 17 skipped, 0 failed**, 1 Starlette/anyio deprecation warning |
| `pip check` | No broken requirements; no dependencies added |
| `compileall app tests` | OK |
| Unused-import scan (stdlib AST) | Clean for all new/changed files; 4 pre-existing unused imports in `tests/test_vlm_mock.py` (not modified) |
| `python -m app.db.migration_verifier` | PASS for 0001 and 0002 (static only) |
| `python -m app.db.migrate --dry-run` / `--apply` | exit 0 (plan only) / exit 2 (refused) |

### 19.3 Next mandatory backend task

After approval of P1, P2 and P6 and the user's go-ahead to start Docker: implement the psycopg `MigrationConnection` adapter and `PostgresSessionRegistry`, apply 0001 and 0002 twice on the project container, and un-skip the 17 `postgres` contract tests (plan §6). Without that approval, the next backend-only task is a real LiveKit `RoomController` design spike, behind the existing seam, ready for the self-hosted server (D6).

## 20. LiveKit room revocation hardening and contract proposal (2026-11-10)

D21 (per-consent-generation rooms) is **accepted for continued development evaluation only**. It is not an approved team contract and is **not verified against a real LiveKit server**. `MEDIA_STREAMING_ENABLED=false` is unchanged. No Docker, image, container or dependency was started or installed. No Flutter, dashboard or Expo file was edited.

### 20.1 Implementation versus verification

| Item | Implemented | Verified |
|---|---|---|
| Room controller (`LIVEKIT_ROOM_CONTROL=livekit`, dev/test only), per-generation rooms (earlier increments) | Yes | Fakes and a JWT model only. **NOT VERIFIED** on a real server |
| Retired-room tombstones: a closed room is never re-created, whatever the close outcome (retry success, queue overflow, any failure kind) | Yes | 11 fake tests; mutation check (3 fail without it) |
| Token-route race guard: atomic `media_snapshot()` plus re-check after `ensure_room` (closes the room again; withholds the token with 503, or 401 if ended) | Yes | 5 route tests + 1 snapshot test; mutation check (4 fail without it) |
| Contract proposal D21, F13–F17, line-by-line shared-doc corrections | `docs/livekit-contract-change-proposal.md` | Awaiting Codex/team approval. Shared contracts **not edited** |
| Real-server integration suite (Tier A: RoomService plus `/rtc/validate`; Tier B: synthetic join) | `backend/tests/integration/` and `docs/livekit-real-server-test-plan.md` | **NOT RUN** (skipped by default; needs approval) |
| PostgreSQL persistence | Migrations prepared | **NOT VERIFIED** (no migration executed on a real database) |

### 20.2 Automated verification

| Check | Exact result |
|---|---|
| Reported baseline (user) | 405 passed, 20 skipped. The last run in this workspace before this increment was 417 passed, 20 skipped (it included the 12 mock-grounding tests) |
| Full `pytest -q` after this increment | **435 passed, 31 skipped, 0 failed**, 1 Starlette/anyio deprecation warning. The 11 extra skips are the opt-in real-server tests |
| LiveKit and session subset (8 files) | 153 passed, 20 skipped |
| `compileall app tests`, `pip check` | OK; no broken requirements; no dependencies added |
| Migration verifier / `migrate --apply` | PASS (static only) / exit 2 (refused) |
| Streaming default | `Settings().media_streaming_enabled == False`; `.env.example` has `MEDIA_STREAMING_ENABLED=false` |

### 20.3 Blockers

1. **Approval to start Docker and pull a pinned `livekit/livekit-server` image** (about 0.1–0.2 GB est.). Needed to run Tier A.
2. **Approval of a join client** (e.g. the LiveKit CLI) for Tier B, the participant-disconnect proof.
3. **Codex/team approval of D21 and F13–F17**, then apply the corrections in proposal §3.
4. **Decisions:** D17 (viewer scope on withdrawal), D20 (token TTL; needs the A9 measurement) and C1 (`auto_create: false` in the deployment checklist).
5. **PostgreSQL:** P1, P2 and P6 approvals.

## 21. Overnight sprint (2026-11-10)

Details: `docs/overnight-development-handoff.md` (work, files, commands, device checklist) and `docs/implementation-audit.md` (task and feature status, security review).

| Check | Exact result |
|---|---|
| Backend `pytest -q` | **580 passed, 32 skipped, 0 failed** (start: 435 / 31). The skips are LiveKit server (11), PostgreSQL (21) |
| Flutter `analyze` / `test` | No issues / **56 passed** |
| Dashboard `npm run build` | OK |
| APK | Built 01:25:38, SHA-256 `21ab21f7…e9a0`; **not installed** (device disconnected) |

- **M1-03 / M1-04:** remain **PARTIAL** until the newest build passes the handoff §4 checklist and backend logs show 201/200 cleanup.
- **Recoverable task IDs verified complete:** 2 (M1-02, M3-01). The official 74-task list is unavailable.

## 22. Continue-session snapshot (2026-11-11)

Branch **`feature/continue-real-ai-integration`** (commit `3880566` plus uncommitted work). Authoritative detail: **`docs/implementation-audit.md` §10**.

| Check | Exact result |
|---|---|
| Backend `pytest -q` (no PostgreSQL env) | **662 passed, 45 skipped**, 1 deprecation warning |
| Backend PostgreSQL integration (`TEST_DATABASE_URL` set) | **1 passed, 7 skipped** until the Docker image includes **pgvector** (`pgvector/pgvector:pg16`) and migration **0005** is applied |
| Dashboard `npm run build` | **PASS** |
| Flutter | **NOT RUN** in this environment |

**Increment this session:** migration **0005** (pgvector + `clip_embedding`), OpenCLIP embedding provider scaffold (`EMBEDDING_*`), LiveKit **`operator`** role (`can_publish_data` without A/V), capabilities field `image_embeddings`. **Not verified:** real model inference, pgvector on your host until the container image is upgraded, end-to-end phone→dashboard workflow.

## 24. Continue-session update (2026-11-11, Phase 2)

| Check | Exact result |
|---|---|
| Unified Team Document in `docs/reference/` | **Not present yet** — reconcile pending when copied |
| `open-clip-torch` in `backend/.venv` | **Installed** 2.26.1; `torch` **2.15.0+cpu** (unchanged) |
| OpenCLIP checkpoint inference | **NOT VERIFIED** — no weights downloaded |
| Compatible checkpoint | OpenCLIP **ViT-B-32** → `open_clip_pytorch_model.bin` or `.pt` state dict (**512-d**); see `docs/vision-model-setup.md` §3 |
| Backend `pytest -q` (no PG env) | **743 passed, 44 skipped** |
| Task **22** OpenCLIP | **PARTIAL** — pipeline + DB + deps installed; real checkpoint test still skipped |
| Task **40** Semantic retrieval | **PARTIAL** — `QuestionService._retrieve_semantic` + `relevance_score`; tasks **59** tests added |
| Task **24** Frame persistence | **PARTIAL** — `VISUAL_MEMORY_BACKEND=postgres` opt-in (dev/test); default **memory** |
| Task **14** LiveKit LAN | **PARTIAL** — `livekit/docker-compose.example.yml` + README (no image pull) |
| Task **28** Operator grants | **PARTIAL** (uncommitted) — JWT tests pass |

## 25. Continue-session update (2026-11-11, citations + dedup phase)

| Check | Exact result |
|---|---|
| Backend `pytest -q` (no `TEST_DATABASE_URL`; PG tests skip) | See latest run in §26 |
| Backend `pytest -q` (`TEST_DATABASE_URL` set) | See latest run in §26 |
| HTTP E2E (Postgres visual memory + semantic Q&A) | **5 tests** in `test_e2e_semantic_qa_http.py` (frame → PG → question → citations) |
| Task **40** Semantic retrieval + citations | **PARTIAL** — semantic frames in `retrieved_frame_ids`; grounded `similar` intent cites `evidence_refs` with `relevance_score`; tests in `test_grounding_semantic_citations.py` |
| Task **41** Image similarity in pipeline | **PARTIAL** — CLIP near-duplicate after inference (`near_duplicate` issue, status `duplicate`); threshold `FRAME_EMBEDDING_DUPLICATE_MAX_DISTANCE=0.06` |
| Task **24** Postgres visual memory | **PARTIAL** — lifespan + record/search tests in `test_postgres_visual_memory_lifespan.py`; default **memory** |
| Task **14** Client LiveKit | **PARTIAL** — React + Flutter scaffolds only; **NOT VERIFIED** on device |

## 26. Session registry + PostgreSQL (2026-11-11)

| Check | Exact result |
|---|---|
| `PostgresSessionRegistry` | Implemented (`SESSION_REGISTRY_BACKEND=postgres`, dev/test + `DATABASE_URL`) |
| FK coherence | `VISUAL_MEMORY_BACKEND=postgres` **requires** `SESSION_REGISTRY_BACKEND=postgres` |
| HTTP E2E semantic pipeline | **No manual `assistant_sessions` seeding** — `test_e2e_semantic_qa_http.py` (5 tests) |
| PG integration suite | **19 passed, 1 skipped** (with `TEST_DATABASE_URL`) |
| Full backend `pytest -q` | **768 passed, 36 skipped**, 1 warning (~78s) |
| Full backend with `TEST_DATABASE_URL` | **19 passed, 1 skipped** in `tests/integration/postgresql` |
| Task **4** PostgreSQL session metadata | **PARTIAL** — registry + migrations; not production-default |
| Unified Word doc in `docs/reference/` | **Still missing** |

## 27. Registry contract + SmolVLM skeleton (2026-11-11)

| Check | Exact result |
|---|---|
| Session registry contract (`memory` + `postgres`) | **44 passed** per run when `TEST_DATABASE_URL` set (`test_session_registry_contract.py`) |
| Postgres purge semantics | Aligned with in-memory (`purge_after` uses caller `retention_seconds`; `session_expired` audited once) |
| Full backend `pytest -q` + `TEST_DATABASE_URL` | **795 passed, 16 skipped**, 1 warning (~49s) |
| PostgreSQL integration dir | **19 passed, 1 skipped** (unchanged) |
| Task **42** SmolVLM provider | **PARTIAL** — Transformers offline runtime + ephemeral ingest previews; **no real inference verified** |
| Tests added | `test_smol_vlm_provider.py`, `test_smol_vlm_runtime.py`, opt-in `tests/integration/test_smol_vlm_real.py` |
| Full backend + `TEST_DATABASE_URL` | **798 passed, 19 skipped**, 2 warnings (~88s) |
