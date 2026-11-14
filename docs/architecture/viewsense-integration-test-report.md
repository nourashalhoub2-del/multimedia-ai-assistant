# ViewSense — integration test report

| Field | Value |
|-------|--------|
| **Date** | 2026-11-13 (Task **39** gate run) |
| **Environment** | Windows 10, Python 3.11.5, Node/npm (dashboard) |
| **Flutter** | SDK **not on PATH** — Flutter tests **not executed** |

Legend: **MOCK** = injected fakes / TestClient; **REAL** = subprocess, DB, or model on disk; **LAN** = multi-host/device.

---

## Backend (full suite)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `cd backend && python -m pytest -q --tb=no` | **1** | **849 passed**, **41 skipped**, **2 failed** | MOCK + unit/API |
| Failures | — | `test_smol_vlm_runtime.py` (2) — local SmolVLM/env ABI | REAL blocked |

### Focused speech (Task 33–34)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_faster_whisper_stt.py tests/test_stt_metrics.py tests/test_speech_pipeline.py tests/test_voice_questions.py -q` | **0** | **55 passed** | MOCK STT |
| `pytest tests/test_piper_readiness.py -q` | **0** | **4 passed** | MOCK Piper paths |
| `pytest tests/integration/test_stt_real_faster_whisper.py` | — | **NOT RUN** | REAL STT opt-in |
| Real Piper binary | — | **NOT RUN** | REAL TTS |

---

## Dashboard

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `npm run typecheck` | **0** | Pass | Static |
| `npm test -- --run` | **0** | **19 passed** (4 files) | MOCK `fetch` |
| `npm run build` | **0** | Vite production build OK | Static |

Live browser + screen reader: **NOT RUN**.

---

## Flutter

| Command | Exit | Result |
|---------|------|--------|
| `flutter test` | — | **NOT RUN** (no SDK) |
| Authored tests | — | Task 35: `pcm_wav_test.dart` (3), `voice_question_controller_test.dart` (3), plus Task 31/29/client tests |
| Real microphone / device | — | **NOT VERIFIED** |

### Backend speech (Task 35 regression)

| Command | Exit | Result |
|---------|------|--------|
| `pytest tests/test_voice_questions.py tests/test_faster_whisper_stt.py -q` | **0** | **26 passed** (mock orchestration) |

---

## PostgreSQL / Docker

| Suite | Status |
|-------|--------|
| `TEST_DATABASE_URL` integration | **Skipped** unless env set |
| Migration apply on laptop | **BLOCKED** when Docker engine unavailable |

---

## LiveKit (Task 14 — 2026-11-13)

| Command | Exit | Result |
|---------|------|--------|
| `pytest tests/test_livekit_token_*.py tests/test_livekit_operator_grants.py -q` | **0** | **27 passed** |
| `python scripts/livekit_preflight.py ws://127.0.0.1:7880` | **1** | Connection refused (no server) |
| `python scripts/livekit_preflight.py ws://192.168.1.119:7880 --phone-test` | **1** | Connection refused |
| `docker version` | **1** | Docker Desktop engine **not running** |
| `LIVEKIT_INTEGRATION=1` integration | — | **NOT RUN** |
| Phone ↔ laptop video | — | **NOT VERIFIED** |

### Task 37 data messages (dashboard unit)

| Command | Exit | Result |
|---------|------|--------|
| `npm run typecheck` | **0** | Pass |
| `npm test -- --run` | **0** | **25 passed** (incl. `sessionEvents.test.ts` 6) |
| `npm run build` | **0** | Pass |
| Mobile→dashboard `publishData` on LAN | — | **NOT VERIFIED** |

### Task 38 frame ingest worker

| Command | Exit | Result |
|---------|------|--------|
| `pytest tests/test_frame_ingest_worker.py tests/test_livekit_frame_sampler.py -q` | **0** | **18 passed** |
| Production queue under real vision load | — | **NOT MEASURED** |

### Task 36 questions ← vision evidence (mock VLM)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_questions_vision_wiring.py tests/test_questions_api.py tests/test_frame_ingestion_api.py tests/test_vlm_mock_grounding.py tests/test_workflow_memory_qa.py tests/test_grounding_semantic_citations.py -q` | **0** | **59 passed** | MOCK ingest + MockVlm |
| Real `VISION_DETECTOR`/`VISION_OCR` → Q&A | — | **NOT RUN** | REAL blocked |

---

## Vision / OCR

| Test | Status |
|------|--------|
| Fake runtime / contracts | **MOCK** — pass |
| `test_vision_models_real.py` | Opt-in REAL |
| User-reported isolated OCR venv | **REAL** (historical, outside default CI) |

---

## User journey verification matrix

| Step | Code exists | Verified E2E |
|------|-------------|--------------|
| 1–4 Flutter open, consent, session | Yes | Device **NOT RUN** |
| 5–7 Mobile LiveKit publish | Yes | LAN **BLOCKED** |
| 8 Dashboard video | Yes (LiveStreamPanel) | LAN **BLOCKED** |
| 9–14 Frame sampler → vision → store | Partial | Operator ingest **NOT E2E** |
| 15 Dashboard frames/history | Yes | **MOCK** fetch tests |
| 16–19 Q&A + grounded answer | Yes | Mock VLM default |
| 20 Speech STT/TTS | Adapters | **MOCK** orchestration |
| 21 Consent end / cleanup | Yes | Partial tests |

---

## Distinction summary

| Category | Verdict |
|----------|---------|
| Mocked automated regression | **Backend 849**, **Dashboard 19** — strong |
| Real model inference (STT/TTS/VLM/YOLO) | **Not verified** in this session |
| Real HTTP mobile/dashboard | Partial historical loopback only |
| Physical device | **Outstanding** |

Do **not** treat pytest green alone as MVP complete.

---

## Task 39 — Week 2 gate (2026-11-13)

**Decision: NOT PASSED.** Full matrix: `docs/architecture/viewsense-week2-gate-report.md`.

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_livekit_token_service.py tests/test_livekit_token_api.py tests/test_livekit_operator_grants.py -q` | **0** | 27 passed | MOCK — JWT only |
| `python scripts/livekit_preflight.py ws://127.0.0.1:7880` | **1** | Connection refused | REAL probe |
| `pytest tests/test_questions_vision_wiring.py tests/test_voice_questions.py tests/test_frame_ingest_worker.py -q` | **0** | 23 passed | MOCK ingest/Q&A/speech |
| `npm test -- --run` (dashboard) | **0** | 25 passed | MOCK LiveKit panel |
| `docker version` | **1** | Engine unavailable | BLOCKER |
| `flutter test` | — | **NOT RUN** | SDK not on PATH |

| W2 leg | Verdict |
|--------|---------|
| Token API | **MET** (mocked tests) |
| LiveKit server + LAN video | **BLOCKED** |
| Frame OCR/YOLO JSON | **PARTIAL** (fake vision in pytest) |
| Q&A + MockVlm + store | **MET** (Task 36) |
| Speech path | **PARTIAL** (backend mock) |
| Consent / isolation | **MET** (tests) |

### Task 40 semantic retrieval (synthetic vectors)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_semantic_retrieval.py tests/test_grounding_semantic_citations.py tests/test_visual_memory.py tests/test_embedding_validation.py -q` | **0** | **37 passed**, 1 skipped | SYNTHETIC 512-d |
| `pytest tests/test_questions_api.py tests/test_workflow_memory_qa.py tests/test_visual_memory_query.py tests/test_semantic_retrieval.py -q` | **0** | **30 passed** | Q&A + memory regression |
| `tests/integration/postgresql/test_e2e_semantic_qa_http.py` | — | **NOT RUN** | Requires `TEST_DATABASE_URL` |
| Real OpenCLIP `EMBEDDING_PROVIDER=openclip` | — | **NOT RUN** | Weights not approved |

### Task 41 image similarity / near-duplicate (synthetic)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_embedding_near_duplicate.py tests/test_image_similarity_ingest.py -q` | **0** | **9 passed** | Synthetic vectors + `_ColorAxisEmbedder` |
| `pytest tests/test_embedding_near_duplicate.py tests/test_frame_ingestion_api.py tests/test_semantic_retrieval.py -q` | **0** | **29 passed**, 1 skipped | Regression |
| PG `test_e2e_near_duplicate_suppresses_storage` | — | **NOT RUN** | Requires `TEST_DATABASE_URL` |
| Real OpenCLIP on scene images | — | **NOT RUN** | Not approved |

### Task 46 question retrieval routing

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_question_retrieval_router.py tests/test_workflow_memory_qa.py tests/test_grounding.py tests/test_semantic_retrieval.py -q` | **0** | **78 passed** | Rule-based router |
| `pytest tests/test_question_retrieval_router.py -q` | **0** | **12 passed** | Plan matrix only |

### Task 65 failure modes (mocked)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_failure_modes_degraded.py -q` | **0** | **6 passed** | Contract / mock VLM |
| `pytest tests/test_failure_modes_degraded.py tests/test_voice_questions.py tests/test_questions_vision_wiring.py tests/test_frame_ingest_worker.py tests/test_semantic_retrieval.py tests/test_question_retrieval_router.py tests/test_grounding.py -q` | **0** | **95 passed** | Regression 36/38/40/46 |
| Real VLM timeout / LiveKit offline E2E | — | **NOT RUN** | — |

### Task 53 connectivity documentation

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_livekit_preflight_script.py tests/test_cors_policy.py tests/test_livekit_token_service.py -q` | **0** | **13 passed** | Preflight **logic** + CORS + JWT |
| `docs/architecture/connectivity-lan-and-remote.md` | — | Authored | LAN vs remote scenarios |
| LAN / T17 reconnect | — | **NOT VERIFIED** | Task **14** blocked |

### Task 66 data retention and deletion

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_data_retention_deletion.py -q` | **0** | **6 passed** | Mock stores |
| `pytest tests/test_data_retention_deletion.py tests/test_session_cleanup.py tests/test_session_auth.py tests/test_frame_ingestion_api.py -q` | **0** | **164 passed** | Registry TTL + `/end` + DELETE |
| PostgreSQL session purge + pgvector child rows | — | **NOT RUN** | No `TEST_DATABASE_URL` on audit machine |

### Task 54 multilingual answer policy

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_answer_language_policy.py tests/test_answer_language_unified_wave3.py tests/test_questions_api.py tests/test_capabilities_and_runtime.py -q` | **0** | **~20 passed** | Mock API; text **and** voice parity |
| `npm test -- --run` (dashboard) | **0** | **27 passed** | Vitest |
| `flutter test` (mobile) | — | **NOT RUN** | Flutter SDK not on PATH |
| Arabic answer path certified on device | — | **NOT VERIFIED** | Benchmarks 21/33/34/47 pending; `ARABIC_ANSWER_CERTIFIED=false` default |

### Parallel wave 2 (2026-11-13)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_week3_* tests/test_speech_degraded_wave.py tests/test_livekit_session_binding_unit.py tests/test_data_retention_deletion.py tests/test_questions_vision_wiring.py tests/test_semantic_retrieval.py tests/test_failure_modes_degraded.py tests/integration/postgresql/test_postgres_retention_deletion.py -q` | **0** | **35 passed**, **5 skipped** | Mock (+ PG skip) |
| `npm run typecheck` + `npm test -- --run` + `npm run build` | **0** | **27 passed**, build OK | Dashboard |
| `flutter test` | — | **NOT RUN** | SDK missing |

### Parallel wave 10 (2026-11-14)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `python scripts/integration_readiness_probe.py` | **1** | Flutter missing; LiveKit refused; :8000 non-ViewSense | CONFIG |
| `pytest tests/test_device_dashboard_integration_readiness.py tests/test_operator_real_delivery_offline.py -q` | **0** | **4 passed** | MOCK-INT |
| `pytest -q` full | **0** | **961 passed**, **48 skipped** | LOCAL |
| `npm test -- --run` | **0** | **40 passed** | LOCAL |
| `flutter test` | — | **NOT RUN** | — |
| Physical Android | — | **NOT VERIFIED** | — |

### Parallel wave 9 (2026-11-14)

| Command | Exit | Result | Evidence level |
|---------|------|--------|----------------|
| `cd backend && python -m pytest -q` | **0** | **957 passed**, **48 skipped** | Unit/API + Task 62 offline |
| `pytest tests/test_network_interruption_offline.py tests/test_pg_disposable_database_guard.py -q` | **0** | **8 passed** | Mock guards |
| `npm test -- --run` (dashboard) | **0** | **39 passed** | Contract |
| `flutter test` | — | **NOT RUN** | SDK absent; new Dart tests authored |
| PostgreSQL `integration/postgresql/` | — | **NOT RUN** | Opt-in env |
| LiveKit / T17 device | — | **NOT VERIFIED** | — |

### Parallel wave 8 (2026-11-14)

| Command | Exit | Result | Evidence level |
|---------|------|--------|----------------|
| `cd backend && python -m pytest -q` | **0** | **951 passed**, **48 skipped** | MOCK/unit/API |
| `pytest tests/test_task60_bidirectional_offline.py tests/test_pg_disposable_database_guard.py -q` | **0** | **20 passed** | Offline contract + PG guard |
| `npm test -- --run` (dashboard) | **0** | **39 passed** | Operator `message_id` + dedupe |
| `flutter test` | — | **NOT RUN** | No SDK |
| `gh auth status` | — | **Not logged in** | CI execution **NOT VERIFIED** |
| `python scripts/livekit_preflight.py ws://127.0.0.1:7880` | **1** | TCP refused | Task **14** BLOCKED |
| PostgreSQL integration | — | **NOT RUN** | `TEST_DATABASE_URL` unset |

**Operator contract (wave 8):** Dashboard `buildOperatorMessage` sets `message_id`; mobile dedupe prefers `message_id` over `ts`. No delivery ack fields.

### Parallel wave 7 (2026-11-13)

| Command | Exit | Result | Evidence level |
|---------|------|--------|----------------|
| `cd backend && python -m pytest -q --tb=line` | **0** | **945 passed**, **48 skipped**, **0 failed** | MOCK/unit/API (×2 runs) |
| `pytest tests/test_viewsense_mock_e2e_demo.py tests/test_vlm_mock_grounding.py::test_end_to_end_probe_scenario_over_http -q` | **0** | **13 passed** (after fix) | Ordering regression guard |
| `pytest tests/test_task60_bidirectional_offline.py -q` | **0** | **12 passed** | Offline contract mirror |
| `npm test -- --run` (dashboard) | **0** | **36 passed** | Operator + bidirectional contract |
| `python scripts/viewsense_mock_e2e_demo.py` | **0** | 8 steps OK | Task **68** mock (subprocess) |
| `flutter test` | — | **NOT RUN** | SDK not on PATH |
| `gh run list --workflow=flutter-regression.yml` | — | **NOT AVAILABLE** | GitHub CLI not authenticated |
| LiveKit real room | — | **NOT VERIFIED** | Task **14** |

**Workstream A root cause:** `exec_module(viewsense_mock_e2e_demo.py)` set `VLM_PROVIDER=grounded` in pytest parent process → subsequent `secure_client` questions used grounded templates with no injected frames → flaky full-suite failure.

### Parallel wave 6 (2026-11-13)

| Command | Exit | Result | Evidence level |
|---------|------|--------|----------------|
| `pytest tests/test_viewsense_mock_e2e_demo.py tests/test_task60_bidirectional_offline.py -q` | **0** | **6 passed** | Contract / mock |
| `npm test -- --run` (dashboard) | **0** | **32 passed** | Contract unit |
| `flutter test` | — | **NOT RUN** | SDK absent (tests authored) |
| LiveKit LAN delivery | — | **NOT VERIFIED** | — |

### Parallel wave 5 (2026-11-13)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `python scripts/viewsense_mock_e2e_demo.py` | **0** | 8 steps OK | Task **68** mock |
| `pytest tests/test_viewsense_mock_e2e_demo.py -q` | **0** | **1 passed** | Demo smoke |
| `npm run typecheck` + `npm test` + `npm run build` | **0** | **29 passed**, build OK | Dashboard + operator messages |
| `flutter test` | — | **NOT RUN** | SDK absent |
| PostgreSQL | — | **NOT RUN** | `TEST_DATABASE_URL` unset |

### Parallel wave 4 (2026-11-13)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest -q` (full backend) | **0** | **930 passed**, **48 skipped** | Mock/synthetic; SmolVLM load **skipped** on ABI |
| `npm run typecheck` + `npm test -- --run` | **0** | **27 passed** | Dashboard |
| PostgreSQL opt-in | — | **NOT RUN** | `TEST_DATABASE_URL` unset |
| LiveKit LAN | — | **NOT VERIFIED** | Preflight TCP refused |
| Flutter | — | **NOT RUN** | SDK not on PATH |

### Parallel wave 3 (2026-11-13)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| Backend language + week3 + retention + livekit unit slice | **0** | **36 passed**, **5 skipped** | Mock; PG skip |
| `npm run typecheck` + `npm test -- --run` + `npm run build` | **0** | **27 passed**, build OK | Dashboard |
| LiveKit preflight `127.0.0.1:7880` | **1** | TCP refused | Task **14** not LAN-verified |
| `flutter test` | — | **NOT RUN** | SDK missing |

### Task 55 Week 3 gate

| Artifact | Status |
|----------|--------|
| `docs/architecture/viewsense-week3-gate-report.md` | Authored — **NOT PASSED** |
| `pytest tests/test_week3_gate_mock.py tests/test_week3_vision_evidence_integration.py -q` | **0**, **7 passed** | MOCK voice/STT/TTS/VLM + stale/session refs |
