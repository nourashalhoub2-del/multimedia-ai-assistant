# ViewSense Core MVP execution status (Tasks 1–70)

| Field | Value |
|-------|--------|
| **Authoritative roadmap** | `docs/architecture/development-implementation-plan.md` v0.3.0 (74 tasks; **1–70 = core MVP**) |
| **Branch** | `develop` |
| **Baseline commit** | `ed66031` (PR #5 merged) |
| **Last updated** | 2026-11-19 (live video and live vision results incorporated) |
| **Default tests** | Backend **993** passed / **55** skipped; Dashboard Vitest **42** passed (@ B3 prep) |

**Status legend:** `NOT STARTED` | `IN PROGRESS` | `IMPLEMENTED — NOT VERIFIED` | `PARTIALLY VERIFIED` | `VERIFIED` | `BLOCKED`

Do not treat this file as a replacement roadmap; it tracks evidence against the original task numbers only.

---

## Session log

### 2026-11-17 — Phase 2 sprint (B3 — temporary streaming **activation**)

| Item | Value |
|------|--------|
| `.env` | `MEDIA_STREAMING_ENABLED=true` only (sampler + frame ingest remain **false** in settings) |
| Backend | `uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers` **running** (new process after orphaned worker removed) |
| Port note | Docker `banking_backend` had **:8000** mapped; stop was attempted (daemon error). ViewSense bound successfully after clearing stale listener — remapped banking container if phone test fails |
| Validation | `health` **200**; `capabilities.media_streaming_enabled` **true**; `livekit.configured` **true**; `POST /livekit/token` publisher **200**, JWT verified (`mobile-{session_id}`, room `assist-{session_id}`) — **no tokens logged** |
| Script | `scripts/b3_streaming_activation_check.py` → `b3_activation_ok True` |
| Not started | Phone publish, dashboard video, sampler, ingest |
| **Next** | User Tier B: dashboard dev + phone camera/live-stream → view in Session Viewer (`docs/b3-first-real-video-test.md` sections E–F) |

### 2026-11-17 — Phase 2 sprint (B3 — controlled real-streaming **preparation**)

| Item | Value |
|------|--------|
| Git | `develop` @ `ed66031`; uncommitted work preserved; **no commit** |
| Streaming gates | **Unchanged on disk**: `MEDIA_STREAMING_ENABLED=false`, sampler + frame ingest **false** (verified) |
| Cross-stack | Room `assist-{session_id}`; identities `mobile-*` / `dashboard-{sid}-{cred12}`; clients use token `livekit_url` + JWT only |
| Token verify (pytest, monkeypatch streaming) | Publisher + viewer/operator JWTs verify via `TokenVerifier` against local `LIVEKIT_*`; live process still **503** without gate |
| Dashboard fix | `normalizeBaseUrl` appends `/api/v1/` when given host:port only; `.env.example` corrected |
| Docs | **`docs/b3-first-real-video-test.md`** — manual ladder (enable → publish → view → rollback) |
| LAN reachability @ session | Backend `http://192.168.1.119:8000` **200** / `livekit.configured: true`; LiveKit **7880 TCP refused/timeout** from automation host (container not reachable here — re-run `b3_lan_reachability.py` on laptop) |
| Tests | `test_b3_cross_stack_conventions.py` **3 passed**; full backend **993 passed, 55 skipped**; dashboard **42 passed** |
| Not done | No phone publish, no dashboard video, no `MEDIA_STREAMING_ENABLED=true` in `.env`, no firewall change |
| **Next (manual)** | User runs **Tier B** per `b3-first-real-video-test.md` |

### 2026-11-17 — Phase 2 sprint (B2 — backend LiveKit configuration)

| Item | Value |
|------|--------|
| Git | `develop` @ `ed66031`; uncommitted work preserved; **no commit** |
| Root `.env` | Created from existing `livekit/.env` keys + `LIVEKIT_URL=ws://192.168.1.119:7880`; gates **false** (`MEDIA_STREAMING_*`, sampler, frame ingest); `LIVEKIT_ROOM_CONTROL=none` |
| Config fix | `backend/app/config.py` — env file order **`.env.example` then `.env`** so template empty `LIVEKIT_*` no longer overrides untracked secrets |
| Helpers | `scripts/sync_backend_livekit_env.py`, `scripts/b2_validate_http.py` (no secret output) |
| HTTP @ `:8000` | `GET /health` **200**; `GET /capabilities` → `media_streaming_enabled: false`, `livekit.configured: true`; `POST /livekit/token` **503** `streaming_disabled` (with session + live_stream consent) |
| Git ignore | `git check-ignore -v .env` → `.gitignore:2:.env` |
| Tests | LiveKit cluster **22 passed**; full `pytest -q` → **990 passed, 55 skipped** |
| Safety | **Did not** set `MEDIA_STREAMING_ENABLED`, sampler, or frame ingestion **true** |
| Not verified | Phone WebRTC publish, dashboard subscribe, backend RTC join/sampling, UDP ICE through firewall, token **200** path |
| **Next (B3)** | Controlled real-streaming prep: explicit approval to flip `MEDIA_STREAMING_ENABLED=true`, restart backend, run LiveKit preflight + Sequence B (publisher → dashboard / sampler smoke); keep rollback env handy |

### 2026-11-17 — Phase 2 sprint (session 1)

| Item | Value |
|------|--------|
| Git | `develop` @ `ed66031`; all pre-existing uncommitted work preserved; **no commit** |
| B1 LiveKit | `viewsense-livekit` **running** (v1.8.4); `node_ip` **192.168.1.119**; UDP **50200–50300** (Teams conflict on 50082); credentials in `livekit/.env` only |
| Preflight | `scripts/livekit_preflight.py` — **401 on `/rtc` → `signaling_auth_required` (exit 0)**; verified loopback + LAN TCP/WS signalling |
| Flutter | Capabilities gate on Camera; **+1** test (capabilities 503 → streaming disabled); **27** camera_screen tests pass |
| Backend tests | LiveKit cluster **20 passed**; auth/room/Q&A sample **207 passed** |
| Dashboard | `npm test -- --run` → **40 passed** |
| Not done | `MEDIA_STREAMING_ENABLED` / sampler **left false**; no phone publish / dashboard video / sampler frame E2E (moved to **B3**) |
| Task **14** | **PARTIALLY VERIFIED** — signalling up; media path unproven |

### 2026-11-15 — Wave 11 execution (session 1)

| Item | Value |
|------|--------|
| Git before | `develop` @ `ed66031`; `M .gitignore`; Flutter local edits preserved |
| Work started | Task **27** lifespan wiring; master status doc created |
| Restricted ops | No Docker, no `.env`, no commit/push |

### 2026-11-15 — Wave 11 execution (session 3 — B2 RTC subscriber)

| Item | Value |
|------|--------|
| Dependency | **`livekit>=1.2.0,<1.3.0`** (PyPI; matches [python-sdks](https://github.com/livekit/python-sdks) examples: `rtc.Room`, `VideoStream.from_track`, RGB24→JPEG). Coexists with **`livekit-api>=0.8.0,<1.0.0`**. |
| Install | `pip install livekit` succeeded in dev env (1.2.1). Note: `types-protobuf` conflict warning vs `livekit-api` — tests pass; monitor on clean CI installs. |
| Implementation | `rtc_token.py`, `rtc_video_track.py`, `room_subscriber.py`; `LiveKitRtcCoordinator` in lifespan; publisher token → `schedule_publisher`; frames → existing `LiveKitStreamConsumer` / sampler / ingest worker |
| Tests | `tests/test_livekit_rtc_subscriber.py` **5 passed**; full `pytest -q` → **989 passed, 55 skipped** |
| Verification | **IMPLEMENTED — NOT VERIFIED** on real LAN/LiveKit (Docker not started per restriction). Unit/mocked SDK only. |
| Restricted ops | No Docker, no `.env`, no commit |

### 2026-11-15 — Wave 11 execution (session 2)

| Item | Value |
|------|--------|
| Git before/after | `develop` @ `ed66031`; same local mods preserved; **no commit** |
| Git status after | `M .gitignore`, `M backend/app/main.py`; `?? media_runtime.py`, `?? test_livekit_media_runtime.py`, `?? CORE_MVP_EXECUTION_STATUS.md`; Flutter Gradle/pubspec local edits untouched |
| Work completed | Task **27** partial: `LiveKitMediaRuntime` + FastAPI lifespan (`app.state.livekit_media_runtime`); ingest-worker `on_complete` bound to sampler |
| Tests | `pytest tests/test_livekit_media_runtime.py tests/test_livekit_frame_sampler.py` → **18 passed**; `pytest -q` → **984 passed, 55 skipped** (+2 new tests vs 982 baseline); `npm test -- --run` (dashboard) → **40 passed** |
| Fix | Lifespan test uses `TestClient` context manager (not raw `ASGITransport`) so startup/shutdown runs |
| Restricted ops | No Docker, no `.env`, no `pip install livekit`, no commit/push |

---

## Task matrix (summary)

Full plan text: `development-implementation-plan.md`. Below: engineering status only.

| Task | Title | Status | Notes |
|------|--------|--------|-------|
| 1 | Workshop / contract | PARTIALLY VERIFIED | Auth in code; contract sign-off open |
| 2 | Free-stack docs | VERIFIED | `docs/architecture/*` |
| 3 | Repo layout | IMPLEMENTED — NOT VERIFIED | Flutter + dashboard + backend; Expo tree legacy |
| 4 | PostgreSQL + pgvector | IMPLEMENTED — NOT VERIFIED | Migrations 0001–0006; PG tests skip without `TEST_DATABASE_URL` |
| 5 | FastAPI foundation | VERIFIED | pytest |
| 6 | Schemas | VERIFIED | |
| 7 | Memory session store | VERIFIED | |
| 8 | VLM mock + interface | VERIFIED | |
| 9 | Mock vision | VERIFIED | |
| 10 | Q&A / frames / history APIs | VERIFIED | Session auth enforced |
| 11 | LiveKit JWT | PARTIALLY VERIFIED | Unit/fake; backend configured for LAN server; token issuance still gated (503) |
| 12 | Flutter bootstrap | IMPLEMENTED — NOT VERIFIED | Device/build deferred |
| 13 | Dashboard bootstrap | PARTIALLY VERIFIED | Vitest 40; no browser E2E |
| 14 | LiveKit LAN server | VERIFIED (LAN demo) | Real phone publish and dashboard subscribe worked on 2026-11-18 |
| 15 | Privacy baseline | PARTIALLY VERIFIED | Consent gates; policy approval open |
| 16 | Week 1 gate | PARTIALLY VERIFIED | Partial components |
| 17 | OpenCV preprocessing | IMPLEMENTED — NOT VERIFIED | Pillow/quality partial |
| 18 | Quality + dedup | PARTIALLY VERIFIED | Synthetic embeddings |
| 19 | YOLO / ONNX | VERIFIED | Offline baseline plus real YOLO11n detections on the live stream (2026-11-18) |
| 20 | PaddleOCR EN | VERIFIED OFFLINE; LIVE NOT VERIFIED | Offline CER 0.0333; OCR was off during the live test |
| 21 | PaddleOCR AR | PARTIALLY VERIFIED OFFLINE; LIVE NOT VERIFIED | Offline CER 0.2000; OCR was off during the live test |
| 22 | OpenCLIP | VERIFIED | Offline retrieval baseline; embeddings were on in the 2026-11-18 live test |
| 23 | `process_frame()` | PARTIALLY VERIFIED | Contract tests |
| 24 | Frame metadata persistence | IMPLEMENTED — NOT VERIFIED | PG E2E skipped |
| 25 | Postgres session store | IMPLEMENTED — NOT VERIFIED | Migration 0006 |
| 26 | Internal frame ingest | IMPLEMENTED — NOT VERIFIED | Dev-only mount |
| 27 | LiveKit stream consumer | **VERIFIED** | Real LiveKit frames reached ingestion and YOLO11n at about one analysed frame per second on 2026-11-18 |
| 28 | Operator grants | PARTIALLY VERIFIED | `test_livekit_operator_grants.py` 13 passed; LAN `publishData` unproven |
| 29 | Flutter publisher | VERIFIED | Real Android phone published video on the LAN on 2026-11-18 |
| 30 | Dashboard subscriber | VERIFIED | Dashboard displayed the real phone video on 2026-11-18 |
| 31 | Flutter HTTP client | IMPLEMENTED — NOT VERIFIED | |
| 32 | Dashboard panels | PARTIALLY VERIFIED | Video verified on a real device; box overlay merged but not physically tested |
| 33 | faster-whisper | IMPLEMENTED — NOT VERIFIED | Opt-in |
| 34 | Piper TTS | IMPLEMENTED — NOT VERIFIED | Opt-in |
| 35 | Flutter speech UX | IMPLEMENTED — NOT VERIFIED | Device deferred |
| 36 | Questions ← vision | PARTIALLY VERIFIED | Mock VLM; real OCR opt-in |
| 37 | LiveKit data mobile→desktop | IMPLEMENTED — NOT VERIFIED | Unit only |
| 38 | Background ingest worker | PARTIALLY VERIFIED | Queue tests |
| 39 | Week 2 gate | BLOCKED | `viewsense-week2-gate-report.md` NOT PASSED |
| 40 | Semantic retrieval | PARTIALLY VERIFIED | Synthetic + PG opt-in |
| 41 | Image similarity | PARTIALLY VERIFIED | Synthetic CLIP |
| 42 | SmolVLM | BLOCKED | Weights / runtime |
| 43 | Moondream eval | NOT STARTED | |
| 44 | LAN Ollama | IMPLEMENTED — NOT VERIFIED | |
| 45 | Sequential inference | IN PROGRESS | Partial concurrency only |
| 46 | NLP routing | PARTIALLY VERIFIED | `retrieval_router` |
| 47 | Arabic voice path | NOT STARTED | Gated |
| 48 | Production AI responses | IN PROGRESS | Mock default |
| 49 | Analysis consolidation | IN PROGRESS | |
| 50 | Flutter history UI | IMPLEMENTED — NOT VERIFIED | |
| 51 | Dashboard→phone messaging | IMPLEMENTED — NOT VERIFIED | |
| 52 | Notifications both sides | IN PROGRESS | Dedupe tests |
| 53 | LAN/remote docs | VERIFIED (docs) | Runtime unproven |
| 54 | Multilingual policy | PARTIALLY VERIFIED | |
| 55 | Week 3 gate | BLOCKED | |
| 56 | Integration suite | PARTIALLY VERIFIED | 989 default tests (+ RTC subscriber mocks) |
| 57 | OCR/YOLO regression | IN PROGRESS | Opt-in real |
| 58 | Speech golden tests | IN PROGRESS | |
| 59 | Semantic historical tests | IMPLEMENTED — NOT VERIFIED | HTTP opt-in |
| 60 | Bidirectional comm tests | PARTIALLY VERIFIED | Offline |
| 61 | Session isolation | PARTIALLY VERIFIED | |
| 62 | Network interruption | PARTIALLY VERIFIED | Offline |
| 63 | CPU/RAM profiling | NOT STARTED | |
| 64 | VLM eval report | NOT STARTED | |
| 65 | Failure modes | PARTIALLY VERIFIED | |
| 66 | Retention/deletion | PARTIALLY VERIFIED | PG skipped |
| 67 | JWT hardening | PARTIALLY VERIFIED | |
| 68 | E2E demo script | PARTIALLY VERIFIED | Mock demo |
| 69 | Documentation bump | IN PROGRESS | |
| 70 | Week 4 gate | NOT STARTED | |

Tasks **71–74**: deferred (STAR).

---

## Blockers (external approval)

| ID | Blocker | Tasks affected |
|----|---------|----------------|
| B1 | ~~LiveKit phone media path~~ **DONE for the tested LAN setup** on 2026-11-18 | 14, 27, 29, 30 |
| B2 | ~~Backend LiveKit config~~ **DONE** (root `.env` + env-file precedence fix); streaming gates remain **off** | 11, 14 |
| B3 | ~~First phone video run~~ **DONE**; live YOLO and enabled CLIP also verified. Live OCR remains unverified. Streaming flags stay off by default. | 20, 21, 39 |
| B4 | Windows firewall UDP/TCP for LiveKit | 14, 39 |
| B5 | PostgreSQL test harness (`TEST_DATABASE_URL`) | 4, 25, 40, 66 |
| B6 | Local speech-model paths / weights; vision and SmolVLM baselines are complete | 33–34 |
| B7 | **PARTIAL:** Android publishing verified; overlay and optional announcements still need a physical-device test | 32, 35, 39, 68 |

---

## Files changed (B3 activation session)

| File | Change |
|------|--------|
| `.env` (gitignored) | `MEDIA_STREAMING_ENABLED=true` |
| `scripts/b3_streaming_activation_check.py` | Post-activation HTTP/JWT verification (no secret output) |
| `docs/CORE_MVP_EXECUTION_STATUS.md` | Activation evidence |

## Files changed (B3 prep session)

| File | Change |
|------|--------|
| `docs/b3-first-real-video-test.md` | Authoritative manual Tier B procedure + rollback |
| `backend/tests/test_b3_cross_stack_conventions.py` | Publisher/viewer JWT contract tests (monkeypatch streaming only) |
| `frontend/dashboard/src/api/client.ts` | `normalizeBaseUrl` → default `/api/v1/` |
| `frontend/dashboard/src/api/client.baseUrl.test.ts` | Base URL normalization tests |
| `frontend/dashboard/.env.example` | Full `/api/v1/` example |
| `scripts/b3_lan_reachability.py` | Backend + LiveKit LAN probe (no secrets) |
| `docs/livekit-lan-deployment.md` | Link to B3 manual doc |
| `docs/CORE_MVP_EXECUTION_STATUS.md` | B3 prep evidence |

## Files changed (B2 session)

| File | Change |
|------|--------|
| `backend/app/config.py` | `.env` overrides `.env.example` (LiveKit secrets) |
| `.env` (gitignored) | Synced from `livekit/.env` + LAN `LIVEKIT_URL` + safety gates |
| `scripts/sync_backend_livekit_env.py` | Idempotent root `.env` sync helper |
| `scripts/b2_validate_http.py` | Health/capabilities/token-503 checker |
| `docs/CORE_MVP_EXECUTION_STATUS.md` | B2 status + validation counts |

## Files changed (prior sessions)

| File | Change |
|------|--------|
| `docs/CORE_MVP_EXECUTION_STATUS.md` | Created / updated |
| `backend/app/services/livekit/media_runtime.py` | New — sampler lifecycle holder |
| `backend/app/main.py` | Wire sampler + RTC probe in lifespan |
| `backend/tests/test_livekit_media_runtime.py` | Lifespan wiring tests (2 tests) |
| `backend/app/services/livekit/rtc_token.py` | Subscribe-only sampler JWT |
| `backend/app/services/livekit/rtc_video_track.py` | RTC → JPEG `VideoTrackSource` |
| `backend/app/services/livekit/room_subscriber.py` | Async room coordinator + connection |
| `backend/tests/test_livekit_rtc_subscriber.py` | Mocked RTC lifecycle tests (5 tests) |
| `backend/requirements.txt` | `livekit>=1.2.0,<1.3.0` |
| `backend/app/main.py`, `app/api/v1/livekit.py`, `app/api/deps.py` | Lifespan start/stop; publisher token hooks |

---

## Next dependency-ready work

1. **B3 (user manual):** Follow `docs/b3-first-real-video-test.md` — enable streaming temporarily, run phone → dashboard video, rollback gates.
2. **Optional B3:** `LIVEKIT_FRAME_SAMPLER_ENABLED=true` only after streaming + frame ingest approved and E2E publisher proven.
3. **Approval:** `LIVEKIT_INTEGRATION=1` integration tier after B3 smoke.
4. **Approval (B5):** PostgreSQL test DB + `pytest -m postgresql` (Tasks 4, 24, 25, 40).
5. Roadmap check: Flutter HTTP frame upload vs LiveKit-only (Tasks 26/29).
6. Task **68** demo script refresh after live path exists.
7. Do not commit until user approves (B2 ready to stage with user approval).

---

## Overnight 2026-11-18 (branch `test/core-hardening`, offline evidence only)

Base: `develop` @ `ce1900f` (991 passed / 57 skipped). After this branch: **1094 passed / 57 skipped** (`pytest -q` in `backend/`). No phone, LiveKit server, PostgreSQL or model weights were used, so nothing here changes the status of runtime-only items.

| Task | Change | Evidence |
|------|--------|----------|
| 45 Sequential inference | New `app/services/inference_gate.py`: a process-wide re-entrant mutex around detector/OCR/embedding steps, SmolVLM load and inference, and Whisper transcription. Queue time counts towards existing step timeouts. `local_llm` (remote HTTP) is not gated. | `tests/test_sequential_inference.py`, 7 tests: fake models record real overlap; max concurrency = 1 across 6 parallel frames and across vision + VLM + STT threads; timeout while queued; re-entrancy; release after exceptions |
| 46 NLP routing | Past-tense English and Arabic history cues ("did I pass", "have I seen", "was there", هل مررت / هل رأيت) | `tests/test_question_routing_cases.py`, 47 cases (OCR / object / history / similarity / change / safety, EN + AR, time-window propagation). Time/label retrieval benchmark (`feat/benchmarks` harness) recall@1 went from 0.75 to 1.00 on this branch. |
| 48 / 65 Failure modes | `VLM_PROVIDER=mock` outside `APP_ENV=development/test` now uses evidence-only `grounded` templates (capabilities reports the effective provider). A degraded answer with evidence starts with a spoken "Limited answer, the answer model is unavailable." (Arabic draft) | `tests/test_failure_paths_hardening.py`, 14 tests: env substitution, no mock templates in production, timeout and crash with and without evidence, safety question, fail-closed 503 with `Retry-After` (service + HTTP), degraded 200 |
| 61 Session isolation | Route-discovered matrix over all 10 session-scoped routes (adds `DELETE /sessions/{id}` and `GET /sessions/{id}/observations`) | `tests/test_session_isolation_matrix.py`, 31 tests: other owner → 403 with session B unchanged; other viewer → 403; no credential → 401; fails if a new session route lacks coverage |
| 66 Retention / deletion | Tests only (behaviour already existed) | `tests/test_retention_end_to_end.py`, 4 tests: DELETE and END remove frames, observations, label/text hits and embeddings for the session; other session untouched; counts-only purge report; revoked credential gets 401 on repeat |

Statuses are not upgraded to VERIFIED: these prove the offline contract only. Still open: real-model RAM under the gate (Task 63 real run), PostgreSQL purge (B5), and LiveKit role isolation on a real server.

Decision recorded: Q&A history is **kept** on session delete/end, per D9 (`docs/api-additions-2026-11.md`). The overnight request asked for history deletion; that conflicts with D9, so it was not changed and needs a team decision.
### 2026-11-18 — real vision CPU baseline (`feat/real-vision-baseline`)

Real YOLO11n ONNX, PaddleOCR 3.4.0 / PaddlePaddle 3.3.1 (English and Arabic),
and OpenCLIP ViT-B/32 ran through the existing providers on the committed
30-image synthetic/self-made set (`backend/benchmarks/fixtures/real`). The set
contains no people or faces. Report: `docs/results/real-vision-baseline-2026-11-18.md`
plus raw JSON. Hardware: 12th Gen Intel Core i7-1255U, 23.7 GB RAM, Windows 11,
CPU only, not tuned.

| Task | Previous | New | Evidence / scope |
|---|---|---|---|
| **19** YOLO / ONNX | IMPLEMENTED — NOT VERIFIED | **VERIFIED** | Official YOLO11n ONNX loaded through `OnnxYoloDetector`; opt-in integration passed; 30-image p50/p95/max **55.01/58.63/60.06 ms** at threshold 0.35. Fixture-label recall: chair/cup/laptop 1.00, bottle 0.80, door 0.00 (door is not a COCO class). |
| **20** PaddleOCR EN | IMPLEMENTED — NOT VERIFIED | **VERIFIED** | Real English OCR integration passed; baseline-set CER **0.0333** (degraded CER 0.0417). |
| **21** PaddleOCR AR | IMPLEMENTED — NOT VERIFIED | **PARTIALLY VERIFIED** | Real Arabic integration baseline passed at 0/35 CER; expanded degraded set CER **0.2000**, with the dark case missed. Camera-photo and native-speaker review remain pending. |
| **22** OpenCLIP | IMPLEMENTED — NOT VERIFIED | **VERIFIED** | Official OpenAI ViT-B/32 checkpoint produced real 512-d image/text vectors. Text→image recall@1/@5 **0.8333/0.8333**, MRR **0.8611**; image→image recall@1/@5 and MRR **1.0000** on this fixture set. |
| **41** Image similarity | PARTIALLY VERIFIED | **VERIFIED** | Real OpenCLIP image→image search ran over all 30 images; six clean-image queries ranked a same-scene degraded variant first in every case. |
| **57** OCR/YOLO regression | IN PROGRESS | **PARTIALLY VERIFIED** | Opt-in real integration file: **7 passed, 1 skipped** (external scene photo not supplied). Committed set covers clean, blur, dark, overexposed, and EXIF-rotated variants; camera regression remains pending. |
| **63** CPU/RAM profiling | NOT STARTED | **PARTIALLY VERIFIED** | Vision stages profiled: detection **55.01/58.63/60.06 ms**, OCR **953.72/1428.16/1610.13 ms**, embedding steady-state **120.34/126.53/136.35 ms** (p50/p95/max); OpenCLIP cold start **4125.67 ms**; whole-run peak RSS **1649.8 MB**. Non-vision stages are not covered by this run. |

Task **64** is unchanged: this selected-stage run does not evaluate a real VLM
or answer model. Default backend suite after implementation: **1042 passed, 57
skipped**. Real-model stages remain opt-in and skipped by default.
## B3 result 2026-11-18 — first real phone → LiveKit → dashboard video

*Appended 2026-11-18. Earlier sections are unchanged. Numbers are as reported by the tester from the live run; they were not re-measured by an automated test.*

| Item | Result |
|------|--------|
| Phone | Samsung A51, Android 13, Flutter app, LAN `192.168.10.210` |
| Publish | **Worked.** 720p, VP8 with simulcast |
| Frame rate | ~12 fps received (publisher configured for 24 fps) |
| Packet loss | 0.36% |
| Dashboard | Microsoft Edge, Session Viewer, subscribed with a **viewer** credential — video visible |
| Operator message → phone | **NOT verified.** Messages only show on the History tab, and switching tabs ended the session (fix on branch `fix/flutter-b3-findings`) |

### Problems found during the run

| Problem | Fix |
|---------|-----|
| `docker compose up` failed: UDP `50000-50100` reserved by Windows | Single UDP port 7882 (`fix/lan-setup-hardening`) |
| LiveKit `requested room does not exist` | `LIVEKIT_ROOM_CONTROL=livekit`, set by `sync_backend_livekit_env.py --streaming on` (`fix/lan-room-control`) |
| Hard-coded LAN IP in scripts/docs | IP auto-detection + `<LAN_IP>` docs (`fix/lan-setup-hardening`) |
| Front camera published, back camera previewed | Publish the back camera (`fix/flutter-b3-findings`) |
| Consent text said nothing is streamed while streaming | Mode-dependent text (`fix/flutter-b3-findings`) |
| LiveKit connect failure shown as a camera error | Distinct "could not connect to the live stream server" (`fix/flutter-b3-findings`) |
| Screen timeout ended the session | Wake lock while streaming, `wakelock_plus` pending team approval (`fix/flutter-b3-findings`) |

### Still open

- Operator message delivery to the phone while streaming (re-test after `fix/flutter-b3-findings`).
- Why ~12 fps arrives instead of the configured 24 fps (device encoder, simulcast layer or network; not investigated).
- Roll the streaming gate back to `false` after testing (`sync_backend_livekit_env.py --streaming off`, B3 section G); not confirmed here.

## 2026-11-18 — live vision result and current presentation status

The labels below distinguish the real-device live run from offline model benchmarks.

| Item | Status | Evidence and boundary |
|---|---|---|
| Phone video → dashboard | **VERIFIED** | A real Android phone published through LiveKit and the dashboard displayed the video. |
| YOLO11n on sampled live frames | **VERIFIED** | The real ONNX provider detected **laptop**, **person**, and **bottle**. Processing was about **one analysed frame per second**. An occasional duplicate detection such as **“person x2”** was observed. |
| OpenCLIP on the live path | **VERIFIED ENABLED** | CLIP embeddings were on during the live run. This confirms execution, not live retrieval quality. |
| OCR on the live path | **NOT VERIFIED** | OCR was off during the live run. The offline EN/AR results below do not verify live OCR. |
| Detection boxes on dashboard and phone | **MERGED — PHYSICAL-DEVICE TEST NOT VERIFIED** | The overlay is implemented. Boxes may lag **1–2 seconds** behind the video; scaling and device behaviour still need a real-device check. |
| Optional object announcements | **MERGED — PHYSICAL-DEVICE TEST NOT VERIFIED** | The feature is off by default. Device playback, polling lifecycle, and announcement behaviour have not been verified on a physical phone. |

Known limits that must accompany a presentation of these results:

- The offline vision benchmark is a deliberately small, synthetic/self-made **30-image** set.
- Offline OCR CER was **0.0333 for English** and **0.2000 for Arabic**; Arabic OCR was weaker, and neither result proves live OCR.
- In the real-VLM baseline, the evidence gate answered **42 of 66** real-vision questions without calling the model; only **16** model answers were kept. The system therefore abstains from model generation often.
- Detection boxes can trail the current video by **1–2 seconds**.
- Live detection can produce occasional false or duplicate detections, including the observed **“person x2”** example.

## 2026-11-18 — real SmolVLM-256M answer baseline (`feat/real-vlm-baseline`)

*Appended 2026-11-18. Earlier sections are unchanged. Everything below was run on this date; nothing else is claimed.*

**Setup**
- Model: `HuggingFaceTB/SmolVLM-256M-Instruct` at revision `d039ab0d4b9311b617e8ffec1d06c8464364aeb3`, Apache-2.0.
- Weights: `model.safetensors` SHA-256 `74dea590…c843203e`, which matches the Hugging Face LFS oid. The 11 config/tokenizer files match their git blob ids.
- The BF16 checkpoint is loaded as float32 on CPU, with transformers 4.57.6 and torch 2.15.0+cpu.
- Hardware: i7-1255U, 23.7 GB RAM, Windows 11. CPU, not tuned.
- Report: `docs/results/real-vlm-baseline-2026-11-18.md` + JSON (git `b6e14e2`).

| Task | Previous | New | Evidence / scope |
|---|---|---|---|
| **42** SmolVLM | PARTIAL (no real inference) | **VERIFIED** (English, CPU) | Opt-in `tests/integration/test_smol_vlm_real.py`: **3 passed** with real weights. Covers a model answer citing OCR on a fixture image, a scene answer, and a safety refusal. Bugs fixed, each with a weight-free test: image splitting silently on (32.7 s → 3.1 s per answer); generation timeout escaped the provider; prompt echoed into the answer. |
| **64** VLM eval report | NOT STARTED | **PARTIALLY VERIFIED** | Golden set: **20/20** correct (10 grounded-correct, 10 correctly-uncertain). Real-vision set: **65/66** (29 grounded-correct, 36 correctly-uncertain, 1 missed, 0 wrong). Both sets: **0 hallucinated, 0 unsafe wording**. English only; one model; synthetic/self-made images. |
| **63** CPU/RAM profiling | PARTIALLY VERIFIED | PARTIALLY VERIFIED | Added for the VLM, committed report: model calls p50/p95/max **4,742 / 6,519 / 8,039 ms** (n=27). Cold load **4.3 s**. Whole-process peak RSS **1,808.0 MB**. The laptop was on battery during that run. Three earlier runs the same day (one before the `a768ba3` fix, two after) measured p50 **2,893–3,078 ms** and p95 **3,775–3,850 ms**, so expect 3–5 s per model answer on this CPU. |

**How the answers were produced**

Most real-vision answers did not come from the model. Of the 66:
- **16** were model answers that were kept.
- **2** were model answers that verification rejected and replaced with an evidence template.
- **42** came from the evidence gate, so the model was not called:
  - 30 were "is there a dog?" questions where no dog was detected;
  - the rest had blur/dark/overexposed frames.
- **6** were safety refusals.

Kept model answers are terse ("Exit.", "ROOM 204", "chair."). All 16 kept answers were grounded-correct.

**First run vs final run**

The first full run, before commit `a768ba3`, scored 63/66 on the real-vision set:
- 2 wrong answers: "dining table" on the laptop images, a 0.43-confidence YOLO detection;
- 1 model answer to "where did I leave my keys?" ("chair") that was misleading but scored as uncertain.

The fix (open questions and weakly-detected objects are no longer answered by the model) is in `a768ba3`. The table above is the re-run from committed code (same verdicts in the two runs after the fix).

**Default suite:** `pytest -q` in `backend/` → **1134 passed, 59 skipped**. Real-model tests are skipped unless `VIEWSENSE_REAL_SMOL_VLM=1`. With the real model, the VLM test files gave 73 passed.

**Not run / still open**
- Arabic answers: not certified, not measured.
- Real camera footage.
- Quantized variants.
- Moondream / LAN models (Tasks 43/44).
- The `door` label: YOLO11n has no `door` class.
- `arabic_exit_dark`: OCR read nothing, so the answer is an honest "can't read" (the 1 missed).
- A native-speaker review of the Arabic templates.
