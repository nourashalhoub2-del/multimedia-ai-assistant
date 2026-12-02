# ViewSense — comprehensive technical audit (Tasks 1–70)

| Field | Value |
|-------|--------|
| **Date** | 2026-11-13 |
| **Branch** | `develop` (extensive uncommitted team work preserved) |
| **Upstream** | `origin/develop` @ merge PR #3 (`0062d55`) |
| **Plan** | `docs/architecture/development-implementation-plan.md` v0.3.0 |
| **API** | `docs/api-contract.md` (+ session-auth, frame-ingestion proposals) |

## Executive summary

ViewSense is a **multi-surface MVP** (Flutter mobile, FastAPI backend, React dashboard, PostgreSQL/pgvector, self-hosted LiveKit) for visually impaired users. **Core API, session security, consent gates, vision contracts, dashboard clients, and speech orchestration are largely implemented in code**, but **end-to-end integration with real media, real models, and LAN LiveKit is not verified** on the development laptop (i7-10510U, 8 GB RAM, no CUDA).

| Layer | Implementation | Integration verified |
|-------|----------------|----------------------|
| Backend APIs + auth | Strong | HTTP TestClient + live loopback subsets |
| Vision pipeline | Adapters + ingestion | Real YOLO/OCR opt-in only; default mock/none |
| LiveKit | JWT, publisher/subscriber code | Real server/device **BLOCKED** |
| Dashboard | Session viewer, panels, LiveKit panel | Vitest + build **VERIFIED**; browser/LAN **NOT** |
| Flutter | Camera, session, HTTP client, LiveKit publisher code | `flutter` **NOT ON PATH** in audit env |
| Speech | faster-whisper + Piper adapters | Mock/fake subprocess tests only |
| PostgreSQL | Migrations 0001–0006, adapters | Docker/harness **opt-in** |

## Component classification (condensed)

| Component | Class | Notes |
|-----------|--------|-------|
| FastAPI foundation (5–10) | Implemented + verified | 849+ pytest pass (see integration report) |
| Session auth / isolation (61, 67) | Implemented + verified | Enforced mode; extensive tests |
| Vision adapters (19–23) | Implemented, not verified | Weights/runtime approval |
| Frame ingest internal (26) | Implemented, not verified | Flag-gated |
| LiveKit sampler (27) | Partial / blocked | Needs `livekit` RTC + Task 14 |
| Mobile publisher (29) | Implemented, not verified | No device run |
| Dashboard subscriber (30) | Local verified / LAN blocked | §23 audit |
| HTTP clients (31–32) | Local verified | Flutter E2E blocked |
| STT (33) | Mock verified / real blocked | No checkpoint download |
| TTS (34) | Adapter + fake piper tests | `piper_readiness` AR gating added 2026-11-13 |
| Mobile voice client (35) | Partial | `voice_question_client.dart` (WAV upload only; no mic) |
| VLM SmolVLM (42) | Blocked | 2 env-specific test failures |
| Week gates (16, 39, 55, 70) | Task **39 assessed** — **NOT PASSED** | `viewsense-week2-gate-report.md`; token+Q&A mock only |

Full per-task matrix: `docs/architecture/full-project-completion-audit.md` (updated this session).

## Repository layout

| Path | Role |
|------|------|
| `backend/` | FastAPI, vision, speech, LiveKit, sessions |
| `frontend/mobile_flutter/` | Owner mobile app |
| `frontend/dashboard/` | Viewer/operator dashboard |
| `database/migrations/` | SQL migrations incl. session store `0006` |
| `livekit/` | Docker compose example |
| `docs/` | Architecture, contracts, audits |

## Teammate / Git signals (recent)

Recent merge **#3** (`feature/continue-real-ai-integration`): postgres sessions, pgvector memory, embeddings, SmolVLM plumbing (`d9cbb93`). Uncommitted work spans Tasks **20–33** (vision, LiveKit, dashboard panels, STT) — **do not discard**.

## Security posture (high level)

- Session bearer required on scoped routes; legacy mode dev-only.
- Consent checked before ingest, vision, voice.
- No raw frame persistence in public API by default; redacted logging option.
- CORS hardened; capabilities endpoint exposes states only (no paths).
- Open: production LiveKit LAN demo; release Android INTERNET manifest.

## Hardware constraints (enforced in code/config)

- CPU STT (`int8`), lazy model load, `local_files_only`.
- Piper subprocess with bounded output; no shell.
- Frame sampling 333–1000 ms; concurrency limits on voice and ingestion.

## Critical path to coherent MVP demo

1. Task **14** — LiveKit server on LAN.
2. Tasks **19–20** — one real OCR/YOLO frame into store.
3. Tasks **27 + 29 + 30** — publish → sample/sample-ingest → dashboard video.
4. Task **42 or 44** — one non-mock answer path on 8 GB RAM.
5. Tasks **33–35** — optional voice round-trip with approved local models.
6. Tasks **39 / 68** — scripted demo with honest capability flags.

## Documents cross-reference

| Document | Purpose |
|----------|---------|
| `viewsense-master-completion-report.md` | What was reused, added, blocked this program |
| `viewsense-integration-test-report.md` | Commands, exit codes, mocked vs real |
| `implementation-audit.md` | Sprint-level history + Tasks 30–33 §§ |
| `full-project-completion-audit.md` | Tasks 1–70 matrix |
