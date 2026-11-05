# Member 3 — Week 1 Progress Summary

| Field | Value |
|-------|--------|
| **Author** | Member 3 (Backend & AI) |
| **Branch** | `feature/backend-ai` |
| **Date** | 2026-11-05 |
| **Scope** | Steps 1, 2, 3, 3.1, and 4 (M3-01 through M3-04 + LiveKit token) |

This document summarizes deliverables completed before pausing development for the week. It does **not** change the agreed four-week sprint plan in `docs/project-planning/`.

---

## 1. Project overview and Member 3 responsibilities

**Product:** Multimedia AI Assistant for visually impaired users — camera evidence, grounded Q&A, LiveKit streaming, dashboard history.

**Member 3 owns (per `AGENTS.md` and API contract §5):**

- FastAPI HTTP routes and error handling
- VLM orchestration and adapter layer
- In-memory storage (later PostgreSQL) for session-scoped frames and Q&A
- LiveKit access tokens and (future) server-side stream consumer
- Internal coordination with Member 2 evidence shapes; no changes to M2 vision pipelines in this branch

**Stack on this branch:** Python 3.11, FastAPI, Pydantic v2, pytest, `livekit-api` (Step 4 only).

---

## 2. Completed steps (1 → 4)

### Step 1 — Schemas, storage, mock vision (M3-02 foundation)

- Pydantic models aligned with `docs/api-contract.md` §2: `BoundingBox`, `OcrLine`, `ObjectDetection`, `FrameEvidence`, `EvidenceRef`, `Uncertainty`
- API-oriented schemas: `questions`, `frames`, `history`
- `SessionStore` protocol + `MemoryStore` (session isolation, newest-first lists, cursor pagination `{iso8601}|{uuid}`)
- `MockVisionProcessor` implementing Member 2–shaped evidence for local/tests
- UTC-aware datetime validation on evidence and related types
- Tests: schemas, memory store, mock vision processor

### Step 2 — Mock VLM provider and factory (M3-02 implementation)

- Design doc: `docs/vlm-adapter-design.md`
- `MockVlmProvider`: rule-based OCR/detection grounding, uncertainty levels, safety copy filter
- `create_vlm_provider()` factory (`VLM_PROVIDER=mock` only; unknown provider → `AppError`)
- Config: `VLM_PROVIDER`, timeouts, mock confidence thresholds
- Tests: `test_vlm_mock.py`

### Step 3 — Questions, frames, history APIs (M3-04)

- `POST /api/v1/questions` — language gate (mock: English answers only → 422 `unsupported_language`), evidence retrieval, VLM, persist, contract response
- `GET /api/v1/frames` — frame metadata previews, pagination
- `GET /api/v1/history` — past Q&A, pagination
- Application-scoped `MemoryStore` with test overrides via FastAPI dependencies
- Integration tests for all three routes

### Step 3.1 — Evidence fidelity correction

- Added `SessionStore.list_recent_frame_evidence()` returning full `FrameEvidence`
- `QuestionService` uses `EvidenceFrame.from_frame_evidence()` (removed preview rebuild and invented confidences)
- Integration test: low OCR confidence → `medium` uncertainty through HTTP

### Step 4 — LiveKit token service (M3-03 partial)

- `POST /api/v1/livekit/token` — real JWT via `livekit-api` when `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and `LIVEKIT_URL` are set
- **503** `service_unavailable` when not configured (no placeholder tokens)
- Default room name: **`assist-{session_id}`** when `room_name` omitted (matches contract §4.1 example; team may confirm in workshop)
- Roles: `publisher` (publish + subscribe) vs `viewer` (subscribe only)
- Tests with isolated test credentials + `TokenVerifier`

### Cross-cutting (M3-01)

- FastAPI app: CORS, lifespan, centralized 422/400/503/500 handlers
- `GET /api/v1/health`
- Team API draft: `docs/api-contract.md` v0.1.0
- `.env.example`, `backend/README.md`, `backend/requirements.txt`, `pytest.ini`

---

## 3. Important files created or modified

### Documentation

| Path | Role |
|------|------|
| `docs/api-contract.md` | Shared HTTP contract (draft v0.1.0) |
| `docs/vlm-adapter-design.md` | VLM adapter design (M3-02) |
| `docs/member-3-week-1-progress-summary.md` | This summary |
| `.env.example` | Non-secret configuration template |
| `backend/README.md` | Setup, run, test, LiveKit notes |

### Application code (representative)

| Area | Paths |
|------|--------|
| Entry | `backend/app/main.py`, `config.py` |
| API | `backend/app/api/router.py`, `deps.py`, `api/v1/{health,questions,frames,history,livekit}.py` |
| Core | `backend/app/core/{handlers,exceptions,datetime_utils}.py` |
| Schemas | `backend/app/schemas/{evidence,questions,frames,history,vlm,livekit,health,errors}.py` |
| Services | `backend/app/services/storage/memory_store.py`, `questions/question_service.py`, `vlm/*`, `vision/*`, `livekit/token.py` |

### Tests

| Path | Coverage |
|------|----------|
| `backend/tests/test_health.py` | Health + OpenAPI |
| `backend/tests/test_validation.py` | 422 error shape |
| `backend/tests/test_schemas.py` | Schema validation |
| `backend/tests/test_memory_store.py` | Store isolation, pagination, `list_recent_frame_evidence` |
| `backend/tests/test_mock_vision_processor.py` | Mock M2 pipeline |
| `backend/tests/test_vlm_mock.py` | Mock VLM rules |
| `backend/tests/test_questions_api.py` | POST questions |
| `backend/tests/test_frames_history_api.py` | GET frames/history |
| `backend/tests/test_livekit_token_api.py` | POST LiveKit token |
| `backend/tests/test_livekit_token_service.py` | Room naming, config guard |
| `backend/tests/fixtures/evidence.py` | Shared UUID v4 fixtures |
| `backend/tests/conftest.py` | TestClient + store override |

**Not included in this branch commit:** `docs/project-planning/` (sprint Word generators and `.docx` artifacts) — kept local/untracked unless the team chooses to add them separately.

---

## 4. API endpoints implemented

| Method | Path | Status |
|--------|------|--------|
| GET | `/api/v1/health` | Implemented |
| POST | `/api/v1/questions` | Implemented (mock VLM) |
| GET | `/api/v1/frames` | Implemented |
| GET | `/api/v1/history` | Implemented |
| POST | `/api/v1/livekit/token` | Implemented (requires LiveKit env) |

**Specified but not implemented:** `POST /api/v1/frames/process` (internal M2 hook), stream consumer worker, real VLM provider, auth on public routes.

---

## 5. Architecture and interfaces established

```
Mobile / Dashboard
       │ HTTP (JSON)
       ▼
FastAPI routers ──► QuestionService ──► SessionStore (MemoryStore)
       │                    │                    ▲
       │                    └──► VlmProvider (MockVlmProvider)
       │
       └──► LiveKit token service (env-gated JWT)

Member 2 (future): FrameEvidence ──► add_frame / list_recent_frame_evidence
```

- **`SessionStore` protocol:** `add_frame`, `list_frames`, `list_recent_frame_evidence`, `add_question_answer`, `list_history`
- **`VlmProvider` protocol:** `generate_answer(QuestionContext) -> VlmAnswerDraft`
- **`VisionProcessor` protocol:** mock implementation for tests until M2 pipeline is wired
- **Pagination:** opaque cursor `{datetime}|{uuid}`, newest first, tie-break on UUID string
- **Errors:** `ErrorResponse` JSON; `unsupported_language` (422), `service_unavailable` (503)

---

## 6. Mock vs real functionality

| Capability | Current behavior |
|------------|------------------|
| VLM answers | **Mock** only (`VLM_PROVIDER=mock`); English output; `fr`/`ar` rejected with 422 |
| Vision / OCR / YOLO | **MockVisionProcessor** (deterministic test data), not Member 2 models |
| Frame storage | **In-memory** per process; not PostgreSQL/pgvector |
| LiveKit tokens | **Real JWT** when env configured; otherwise 503 |
| LiveKit room consumer | **Not started** |
| Retrieval / CLIP ranking | **Not implemented** (`relevance_score` usually null) |
| Auth / API keys on public routes | **Not implemented** (contract §8 TBD) |

---

## 7. Tests and results

**Command:** `cd backend && pytest -v`

**Result (2026-11-05):** **43 passed**, **0 failed**, 1 deprecation warning (Starlette TestClient / anyio).

| Suite | Tests |
|-------|-------|
| Health / validation / schemas | 7 |
| Memory store | 6 |
| Mock vision | 2 |
| Mock VLM | 8 |
| Questions / frames / history API | 11 |
| LiveKit | 9 |

---

## 8. Dependencies on Member 1 and Member 2

| Need | From | Blocks |
|------|------|--------|
| Approved second demo language (`fr` vs `ar`) | M1 + team | Multilingual mock/real VLM |
| STT/TTS + LiveKit client integration | M1 | End-to-end demo |
| `participant_identity` convention | M1 + M3 | LiveKit client config |
| Production of `FrameEvidence` from camera pipeline | M2 | Real evidence in store |
| PostgreSQL + pgvector persistence | M2 | Durable frames/history |
| `POST /frames/process` or worker callback | M2 + M3 | Ingesting live frames |
| YOLO label taxonomy, OCR confidence semantics | M2 | Grounding quality |
| Retrieval / `relevance_score` | M2 | Ranked evidence for VLM |

---

## 9. Remaining Member 3 tasks (next weeks — unchanged sprint plan)

- **Step 5:** LiveKit server stream consumer skeleton; frame callback toward M2 pipeline
- **Step 6 (optional):** `POST /api/v1/frames/process` (internal auth TBD)
- **Week 3:** Real VLM provider behind team-approved model; multilingual answers (M3-05)
- **Week 4:** Metrics, hardening, E2E with M1/M2

---

## 10. Explicitly NOT implemented yet

- Stream consumer / worker ingesting LiveKit video
- Real Hugging Face / Ollama / other VLM backends
- PostgreSQL `SessionStore` implementation
- Public authentication and rate limiting
- `client_request_id` idempotency on questions
- `thumbnail_url` on `EvidenceRef`
- Face recognition or navigation safety claims (forbidden by policy)
- Changes to `frontend/`, `database/`, or Member 2 application code

---

## 11. Recommended starting point next development week

1. **Team:** Confirm `docs/api-contract.md` v0.1.0 (room naming `assist-{session_id}`, language policy, 503 vs degraded VLM).
2. **M3 Step 5:** LiveKit consumer skeleton + hook to ingest frames into `MemoryStore` (or M2 processor when available).
3. **M2 parallel:** Wire real `FrameEvidence` into storage so questions use live OCR/detections without mock vision.
4. **DevOps:** Set LiveKit Cloud (or self-hosted) secrets in deployment env only — never in git.

---

## 12. Changelog

| Date | Note |
|------|------|
| 2026-11-05 | Initial summary covering Steps 1–4 and Step 3.1 correction |
