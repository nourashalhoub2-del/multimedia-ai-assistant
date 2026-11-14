# ViewSense — Task 39 Week 2 gate report

| Field | Value |
|-------|--------|
| **Roadmap task** | **39 — Week 2 gate deliverable** |
| **Official definition** | `docs/architecture/development-implementation-plan.md` (Phase 2) |
| **Assessment date** | 2026-11-14 (Wave 10 — gate status unchanged) |
| **Environment** | Windows 10; Flutter **not on PATH**; Docker engine **running**; LiveKit **:7880 refused**; **:8000** occupied by non-ViewSense stack |
| **Gate decision** | **NOT PASSED** — partial implementation and mocked integration only; no demonstrated LAN video + real pipeline E2E |

---

## 1. Official requirement (verbatim)

| Field | Text |
|-------|------|
| **Title** | Week 2 gate deliverable |
| **Description** | **Partial.** Token live; video publishes; ≥1 frame with OCR/YOLO JSON; question round-trip with mock VLM and speech path started |
| **Expected result** | Per sprint W2 gate |

There is no separate numbered acceptance checklist beyond this sentence in the roadmap. This report decomposes it into **seven verifiable criteria** aligned with product intent and the user journey in `docs/architecture/viewsense-integration-test-report.md`.

---

## 2. Evidence taxonomy (read every matrix row through this lens)

| Label | Meaning |
|-------|---------|
| **CODE** | Implementation exists in repo |
| **UNIT** | Automated test passed (mocked deps) |
| **MOCK-INT** | HTTP/TestClient or vitest with fakes |
| **REAL-INF** | Neural/runtime on disk executed |
| **LAN/DEVICE** | Phone, second host, or real WebRTC path |

---

## 3. Requirement-by-requirement evidence matrix

| # | W2 requirement | Status | CODE | UNIT / MOCK-INT | REAL / LAN | Primary evidence |
|---|----------------|--------|------|-----------------|--------------|------------------|
| **R1** | LiveKit **token** live (generation correct) | **MET** (token only) | `backend/app/services/livekit/token.py`, `POST /api/v1/livekit/token` | `pytest tests/test_livekit_token_*.py tests/test_livekit_operator_grants.py -q` → **exit 0**, **27 passed** (2026-11-13) | — | JWT grants: publisher/viewer/operator; consent-aware |
| **R1b** | LiveKit **server** available | **BLOCKED** | `livekit/docker-compose.example.yml`, `docs/livekit-lan-deployment.md`, `scripts/livekit_preflight.py` | Preflight `ws://127.0.0.1:7880` → **exit 1**, `tcp_connect_failed` (2026-11-13) | No listener on `:7880`; `docker version` → engine pipe missing **exit 1** | Token tests ≠ running server |
| **R2a** | Flutter **video publisher** | **PARTIAL** | `frontend/mobile_flutter/lib/livekit/livekit_publisher.dart`, `livekit_token_client.dart`, `livekit_session_scaffold.dart` | Authored: `test/livekit_publisher_task29_test.dart`, `livekit_token_client_test.dart` — **NOT EXECUTED** (no `flutter` on PATH) | **NOT VERIFIED** | Code ready; device/LAN pending Task **14** |
| **R2b** | Dashboard **subscriber** | **PARTIAL** | `frontend/dashboard/src/components/LiveStreamPanel.tsx`, `src/livekit/viewerToken.ts` | `npm test -- --run` → **exit 0**, **25 passed** (2026-11-13) | LAN subscribe **NOT VERIFIED** | Vitest mocks `room.connect`; not WebRTC proof |
| **R3** | ≥1 frame via **intended** ingestion path | **PARTIAL** | Owner HTTP: `POST /api/v1/sessions/{id}/frames`; internal `POST /api/v1/internal/frames/process`; LiveKit sampler + `FrameIngestWorker` (`ingest_worker.py`, `frame_sampler.py`) | `test_frame_ingestion_api.py::test_frame_is_analysed_stored_and_visible_to_questions` — **MOCK-INT** (FakeDetector/OCR) | LiveKit→sampler path **NOT E2E** (Task **14**, **27**) | HTTP ingest path verified in tests; streaming path not |
| **R4** | OCR/YOLO **JSON** on frame evidence | **PARTIAL** (mock vision) | Response + store: `detections[]`, `ocr_lines[]`, `FrameEvidence` + `EvidenceProvenance` | Same ingestion test asserts `["door"]`, `["EXIT"]`; store lists evidence | Real `VISION_DETECTOR` / `VISION_OCR` **NOT RUN** on this machine | Fake engines ≠ real inference |
| **R5** | Question **round-trip**, MockVlm + **stored** evidence | **MET** (mock vision) | `QuestionService` → `SessionStore.list_recent_frame_evidence`; default `VLM_PROVIDER=mock` | `pytest tests/test_questions_vision_wiring.py` (+ related) → **exit 0**, **59 passed** (Task **36** gate, 2026-11-13) | — | Ingest → store → `POST /questions` cites OCR/detection refs |
| **R6** | **Speech path started** (Tasks 33–35) | **PARTIAL** | STT: `FasterWhisperStt`; TTS: `PiperTts`; `piper_readiness.py`; `POST` voice route in `test_voice_questions.py`; Flutter `lib/speech/*`, `VoiceQuestionPanel` | Backend: `pytest tests/test_voice_questions.py tests/test_faster_whisper_stt.py …` → **55 passed** speech subset; focused **23 passed** (wiring+voice+worker) | Real whisper weights / Piper binary **NOT RUN**; `flutter test` **NOT RUN** | Orchestration mocked; device mic/TTS **NOT VERIFIED** |
| **R7** | Consent, auth, isolation, honest uncertainty | **MET** (automated) | `authorize_session`, consent on frames, capabilities disclaimer | `test_frame_ingestion_api.py` (consent 403, cross-session 403); `test_questions_vision_wiring.py` (session isolation); `test_capabilities_and_runtime.py` (no fabricated evidence when detector missing) | — | `GET /capabilities` `answer_provider` separate from vision `ready` |

### Summary counts

| Verdict | Requirements |
|---------|----------------|
| **MET** (within mock scope) | R1 (token), R5, R7 |
| **PARTIAL** | R2, R3, R4, R6 |
| **BLOCKED** | R1b (server), all LAN/DEVICE legs of R2–R3 |
| **NOT STARTED** (for W2 E2E) | Demonstrated sprint demo recording, real model W2 frame |

---

## 4. Gate decision

| Question | Answer |
|----------|--------|
| Does the **codebase** support the W2 journey? | **Yes**, for HTTP ingest + mock VLM + speech orchestration + LiveKit clients |
| Is the **sprint W2 gate** satisfied per roadmap? | **No** |
| Why not? | **No** running LiveKit server, **no** verified video publish/subscribe, **no** real OCR/YOLO frame in gate evidence, **no** executed Flutter/mobile speech E2E |

**Formal decision: W2 gate NOT PASSED.** Treat **27 JWT tests** and **59 Q&A wiring tests** as necessary but insufficient.

---

## 5. Prioritized blocker list

| Priority | Blocker | Blocks W2 criteria | Depends on | Minimum action to unblock |
|----------|---------|-------------------|------------|---------------------------|
| **P0** | LiveKit server not running | R1b, R2, R3 (stream path) | User approval for Docker image pull / compose | Start Docker Desktop → `livekit/docker compose -f docker-compose.example.yml up -d` → `python scripts/livekit_preflight.py ws://<LAN-IP>:7880 --phone-test` **exit 0** → set `LIVEKIT_URL=ws://<LAN-IP>:7880` in `.env` |
| **P0** | `LIVEKIT_URL` loopback on phone path | R2 LAN | Task **14** | Backend must return LAN-reachable URL (`docs/livekit-lan-deployment.md` §1) |
| **P1** | Flutter SDK not on audit machine | R2a, R6 device | Local install | Add Flutter to PATH → `cd frontend/mobile_flutter && flutter test` → device run with `VIEWSENSE_API_BASE_URL` |
| **P1** | Vision weights / runtime not approved | R4 REAL | Tasks **19–20** | Configure `VISION_*` per `docs/vision-model-setup.md`; run opt-in `test_vision_models_real.py` — **do not** claim W2 with FakeDetector |
| **P1** | RTC subscriber package + sampler E2E | R3 stream path | **14**, **27** | `LIVEKIT_INTEGRATION=1` + real room; verify sampler enqueues worker (`test_frame_ingest_worker.py` is queue-only) |
| **P2** | Real STT/TTS binaries | R6 full voice | **33–34** | Opt-in `test_stt_real_faster_whisper.py`; install Piper; keep AR experimental until checklist in `piper_readiness` |
| **P2** | PostgreSQL harness optional for W2 | Persistence at scale | Docker PG | Not required for minimal W2 if memory store used in dev; needed for production parity |

---

## 6. Reproducible W2 demonstration checklist (run when P0–P1 unblocked)

**Prerequisites:** approved `.env` (no secrets in git), LAN IP documented, Docker running, Flutter SDK, optional vision weights.

### A. Infrastructure

1. [ ] Copy `.env.example` → `.env`; set `SESSION_AUTH_MODE=enforced`, `MEDIA_STREAMING_ENABLED=true`, `LIVEKIT_*`, `FRAME_INGESTION_ENABLED=true`.
2. [ ] Start LiveKit: see `docs/livekit-lan-deployment.md` Tier A/B.
3. [ ] `python scripts/livekit_preflight.py ws://<LAN-IP>:7880 --phone-test` → **exit 0**.
4. [ ] Start backend: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000`.
5. [ ] `GET /api/v1/capabilities` — record `answer_provider`, detector/ocr **states** (screenshot/log).

### B. Session + consent

6. [ ] Mobile: create session, grant **camera** (+ **live_stream** if required).
7. [ ] Dashboard: viewer grant, open session viewer.

### C. Live video (REAL LAN)

8. [ ] Mobile: connect LiveKit **publisher**; confirm track published (server room UI or logs).
9. [ ] Dashboard: `LiveStreamPanel` shows remote video (**not** vitest).
10. [ ] End session → both sides disconnect cleanly.

### D. Frame + vision JSON

**Path A (HTTP — acceptable for W2 if product accepts owner upload):**

11. [ ] `POST /sessions/{id}/frames` with owner token → `200`, `stored=true`.
12. [ ] Response includes `detections` and `ocr_lines` JSON (or honest `unavailable` with empty store).
13. [ ] `GET /api/v1/frames?session_id=` shows previews.

**Path B (LiveKit sampler — preferred for streaming story):**

14. [ ] Confirm sampler/worker processed ≥1 frame into store (`FRAME_INGEST_WORKER_ENABLED`).
15. [ ] Same checks as 12–13.

**Evidence file:** save redacted JSON sample under `docs/evidence/w2-frame-sample.json` (no raw images).

### E. Q&A (mock VLM allowed)

16. [ ] `POST /api/v1/questions` with owner auth → answer cites `evidence_refs` matching step 12.
17. [ ] Empty session question → `uncertainty.level == high`.

### F. Speech (started — full optional for W2)

18. [ ] `VOICE_QUESTIONS_ENABLED=true`; `POST /voice-questions` with test WAV (`test_voice_questions.py` pattern).
19. [ ] Mobile: record → upload → play answer TTS (device).
20. [ ] Log whether STT/TTS used **mock** vs **real** in capabilities.

### G. Sign-off row (paste into audit)

| Step | Pass/Fail | Evidence pointer |
|------|-----------|------------------|
| Preflight | | exit code + timestamp |
| Video LAN | | screenshot or recording |
| Frame JSON | | `w2-frame-sample.json` |
| Q&A | | question `answer_id` |
| Voice | | optional |
| **W2 gate** | **PASS only if A–E green with REAL LAN video** | This table completed |

---

## 7. Commands log (this assessment session)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_livekit_token_service.py tests/test_livekit_token_api.py tests/test_livekit_operator_grants.py -q` | **0** | 27 passed | MOCK-INT |
| `python scripts/livekit_preflight.py ws://127.0.0.1:7880` | **1** | Connection refused | REAL probe |
| `docker version` | **1** | Engine pipe missing | Infrastructure |
| `flutter --version` | **1** | Not recognized | Infrastructure |
| `pytest tests/test_questions_vision_wiring.py tests/test_voice_questions.py tests/test_frame_ingest_worker.py -q` | **0** | 23 passed | MOCK-INT |
| `cd frontend/dashboard && npm test -- --run` | **0** | 25 passed | MOCK-INT |

Full backend suite (historical this week): **849 passed**, 2 failed (`test_smol_vlm_runtime`), 41 skipped — see `viewsense-integration-test-report.md`.

---

## 8. Cross-references

| Document | Role |
|----------|------|
| `docs/implementation-audit.md` §36 | Task 39 execution record |
| `docs/architecture/full-project-completion-audit.md` row 39 | Matrix status |
| `docs/architecture/viewsense-integration-test-report.md` | Command catalog |
| `docs/architecture/viewsense-comprehensive-technical-audit.md` | Architecture posture |
| Task **36** §35 `implementation-audit.md` | Q&A ← vision store wiring |

---

## 9. Next highest-value workstreams (after this report)

1. **Task 14** — bring LiveKit server up on LAN (unblocks R1b, R2, R3 stream leg); keep open until demo recorded.
2. **Task 27 + 38** — prove sampler → worker → store on a **real** room (one frame), still with approved or fake vision per policy.
3. **Flutter PATH + `flutter test`** — convert authored tests to executed evidence for Tasks **29**, **31**, **35**.
4. **Task 40+** — semantic retrieval (does not unblock W2); schedule after gate retry or in parallel if staffing allows.

**Do not** mark Task 39 complete in the roadmap until checklist §6G shows **PASS** with LAN video and stored frame JSON.
