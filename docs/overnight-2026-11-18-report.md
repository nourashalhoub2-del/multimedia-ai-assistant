# Overnight run report — 2026-11-18

Base for every branch: `develop` @ `ce1900f`. Nothing was merged or pushed to `develop`/`main`. No
`.env`, secrets, weights or media were committed; no streaming/sampler/ingest flag was turned on in
any committed file; no Docker, LAN servers or system settings were touched; no download above 50 MB
(only ~61 small npm packages from the existing dashboard lockfile, see Task 1).

## Baseline (develop @ ce1900f, measured locally before any change)

| Suite | Result |
|---|---|
| Backend `pytest -q` | **991 passed, 57 skipped** |
| Flutter `flutter analyze` / `flutter test` (3.47.9) | 2 infos (deprecated `roomOptions`, `library_private_types_in_public_api`) / **126 passed** |
| Dashboard `npx vitest run` / `npx tsc --noEmit` | **42 passed** / clean (after restoring missing `livekit-client` from the lockfile) |

## Task summary

| # | Task | Status | Branch | Pushed | PR link |
|---|---|---|---|---|---|
| 1 | Backend + dashboard CI | done | `ci/backend-tests` | yes | https://github.com/nourashalhoub2-del/multimedia-ai-assistant/pull/new/ci/backend-tests |
| 2 | Measurement harness (Tasks 63/64) | done | `feat/benchmarks` | yes | https://github.com/nourashalhoub2-del/multimedia-ai-assistant/pull/new/feat/benchmarks |
| 3 | Flutter deprecation fix | done | `fix/flutter-livekit-roomoptions` | yes | https://github.com/nourashalhoub2-del/multimedia-ai-assistant/pull/new/fix/flutter-livekit-roomoptions |
| 4 | Core hardening (45/46/48/65/61/66) | done (offline scope) | `test/core-hardening` | yes | https://github.com/nourashalhoub2-del/multimedia-ai-assistant/pull/new/test/core-hardening |
| 5 | Bonus B-01 proactive alerts (backend) | done (proposed, off by default) | `feat/bonus-b01-alerts` | yes | https://github.com/nourashalhoub2-del/multimedia-ai-assistant/pull/new/feat/bonus-b01-alerts |
| 6 | Deliverable drafts | done | `docs/deliverables-draft` | yes | https://github.com/nourashalhoub2-del/multimedia-ai-assistant/pull/new/docs/deliverables-draft |
| 7 | Docs housekeeping + this report | done | `docs/status-refresh` | yes | https://github.com/nourashalhoub2-del/multimedia-ai-assistant/pull/new/docs/status-refresh |

**All branches merged together** (local throwaway worktree, not pushed), in the recommended order
below: no conflicts; backend **1158 passed, 57 skipped**; mock benchmark runs.

---

## Task 1 — CI (`ci/backend-tests`)

Files: `.github/workflows/backend-tests.yml`, `.github/workflows/dashboard-tests.yml`.

- Backend: ubuntu-latest, Python 3.13 (matches `backend/.venv` 3.13.12), pip cache,
  `pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu`, `pytest -q`.
  Push + PR to `develop` on `backend/**` or the workflow file.
- Dashboard: Node 22, npm cache, `npm ci`, `npx vitest run`, `npx tsc --noEmit`; push + PR on
  `frontend/dashboard/**` or its workflow.
- Tests: YAML parsed locally (all 3 workflows); backend 991 passed / 57 skipped; dashboard 42 passed, tsc clean.
- **Decision:** the dashboard job is a separate workflow file because a workflow's `paths:` filter
  applies to all its jobs; this keeps each trigger exact without adding a third-party action.
- **Decision:** locally, `frontend/dashboard/node_modules` was missing `livekit-client` (stale
  install). I ran `npm install --no-save` from the existing lockfile (61 packages, no lockfile change)
  only to verify.
- **Not verified:** the workflows have not run on GitHub yet (they run when the PR is opened). The
  CPU torch wheel resolution via `--extra-index-url` is expected but unproven on the runner.

## Task 2 — Measurement harness (`feat/benchmarks`)

Files: `backend/benchmarks/` (`run.py`, `speed.py`, `retrieval.py`, `accuracy.py`, `scoring.py`,
`metrics.py`, `providers.py`, `fixtures.py`, `sysinfo.py`, `report.py`, `README.md`,
`data/golden_qa.json`, `data/retrieval_scenes.json`, `data/time_retrieval.json`),
`backend/tests/test_benchmarks_metrics.py`, `backend/tests/test_benchmarks_scoring.py`,
`docs/results/README.md`, `docs/results/benchmark-mock-baseline.md/.json`.

- `python -m benchmarks.run --providers mock|real --out ../docs/results/ [--iterations N]`
- Speed: p50/p95/mean/max per stage: decode/preprocess, quality check, detection, OCR, embedding,
  store write, retrieval, VLM, question end-to-end, STT, TTS, plus peak RSS.
- Search quality: image-anchored semantic retrieval (18-image gallery from Pillow scenes and
  `tests/fixtures` OCR images, 126 perturbed queries) gives recall@1/@5 and MRR. Time/label retrieval
  (10 questions over a 12-observation timeline through the real question router) gives the same metrics.
- Answer accuracy: 20-item golden set through `QuestionService`. Verdicts: `grounded_correct`,
  `correctly_uncertain`, `wrong`, `hallucinated`, plus `overconfident`, `missed`, `unsafe_wording`
  (safety-wording check built in).
- Real mode uses the production factories and existing env flags; anything missing prints
  `NOT RUN: <reason>`. A VLM that falls back to templates on every call is reported NOT RUN instead
  of being scored.
- Mock baseline (committed, labelled "MOCK BASELINE — not real model results"): semantic recall@1
  95.2%, recall@5 99.2%, MRR 0.970 (thumbnail embedder, not CLIP); time retrieval recall@1 75%;
  answers: `mock` 95% (1 overconfident), `grounded` 100%, 0 hallucinated, 0 unsafe wording.
- Tests: **1038 passed, 57 skipped** (+47 new).
- **Decisions:** psutil is not installed, so peak RSS uses stdlib/ctypes (no new dependency).
  The branch name follows the queue (`feat/benchmarks`); the earlier local name was renamed before pushing.
- **Not verified:** real-provider runs (no weights on this machine). The real-mode NOT RUN paths
  were exercised with nothing configured and with misconfigured providers.

## Task 3 — Flutter (`fix/flutter-livekit-roomoptions`)

Files: `frontend/mobile_flutter/lib/livekit/livekit_publisher.dart`,
`frontend/mobile_flutter/test/livekit_token_client_test.dart`.

- `RoomOptions` (720p 16:9, 24 fps camera capture; unchanged values) moved from `room.connect(...)` to
  `Room(roomOptions: kPublisherRoomOptions)` in the default room factory. Test helper class made public.
- `flutter analyze`: **No issues found**; `flutter test`: **126 passed**.
- `dart format` also re-indented two lines (whitespace only).
- **Not verified:** on a real phone (B7).

## Task 4 — Core hardening (`test/core-hardening`)

Files: `backend/app/services/inference_gate.py` (new), `vision/pipeline.py`,
`vlm/smol_vlm_provider.py`, `speech/providers.py`, `grounding/intent.py`, `vlm/factory.py`,
`api/v1/capabilities.py`, `api/deps.py`, `questions/vlm_degradation.py`; tests
`test_sequential_inference.py` (7), `test_question_routing_cases.py` (47),
`test_failure_paths_hardening.py` (14), `test_session_isolation_matrix.py` (31),
`test_retention_end_to_end.py` (4); appended "Overnight 2026-11-18" to `docs/CORE_MVP_EXECUTION_STATUS.md`.

- 45: process-wide inference gate across detector/OCR/embedding, SmolVLM load and inference, and
  Whisper. Fake models prove max concurrency = 1.
- 46: past-tense EN/AR history cues. Time-retrieval benchmark recall@1 went from 0.75 to **1.00**.
- 48/65: `VLM_PROVIDER=mock` outside development/test is replaced by evidence-only `grounded`.
  A degraded answer is prefixed with "Limited answer, the answer model is unavailable."
  Fail-closed returns 503 + `Retry-After`.
- 61: route-discovered isolation matrix over all 10 session routes (403 other owner/viewer, 401 none).
- 66: end-to-end purge test (frames, observations, embeddings; other session untouched).
- Tests: **1094 passed, 57 skipped** (+103 new).
- **Decisions on your behalf:**
  - **Q&A history is NOT deleted on session delete/end.** You asked for history deletion, but
    agreed decision D9 (`docs/api-additions-2026-11.md`, `docs/frame-ingestion-contract.md`) keeps it.
    I pinned D9 in a test; changing it needs a team decision.
  - Outside dev, mock is substituted rather than failing startup, so a mis-set env doesn't take
    the service down and users still get honest evidence-only answers.
  - The Arabic "limited answer" prefix is a draft pending native-speaker review.
- **Not verified:** real-model RAM under the gate, PostgreSQL purge (B5), LiveKit role isolation on
  a real server. Statuses were not upgraded to VERIFIED.

## Task 5 — Bonus B-01 alerts (`feat/bonus-b01-alerts`)

Files: `backend/app/schemas/alerts.py`, `backend/app/services/alerts/{__init__,change,service}.py`,
`backend/app/api/v1/alerts.py`, `app/config.py`, `app/main.py`, `app/api/deps.py`,
`app/services/vision/ingestion.py`, `backend/tests/test_proactive_alerts.py` (17),
appended §7 PROPOSED to `docs/api-additions-2026-11.md`.

- `PROACTIVE_ALERTS_ENABLED=false` by default; routes are not mounted when off.
- Event schema, OCR/label deltas, 16×16 thumbnail + histogram change score, silent first-frame
  baseline, 0.6 / 0.35 "Possibly" thresholds, 20 s cooldown per dedup key, per-session on/off.
- `GET /sessions/{id}/alerts?after_seq=` (owner/viewer), `PUT /sessions/{id}/alerts/preferences` (owner).
- Purged with session evidence.
- Tests: static scene → 0; sign A then B → exactly 1; repeats suppressed; low confidence "Possibly";
  cross-session 403; no credential 401; viewer read-only; purge on delete. Full suite **1008 passed, 57 skipped**.
- **Decisions:** the Unified Team Document v2 is not in the repo, so the BONUS-01..06 mapping follows
  your task text, not the document. Event IDs are paired with a per-session `seq` for simple polling.
  OCR text is reported as read (it may contain any words, e.g. a sign saying "SAFE").
- **Not verified:** with real detector/OCR output, on a phone, or in the Flutter/dashboard UI (backend only).

## Task 6 — Deliverables (`docs/deliverables-draft`)

Files: `docs/deliverables/{presentation-outline,team-responsibilities-draft,demo-script,user-feedback-form}.md`.

- All marked DRAFT. The team table is derived from `git log` counts (no emails) and must be
  corrected by each member.
- Demo fallback command verified: `python scripts/viewsense_mock_e2e_demo.py` printed `DEMO COMPLETE`.
- **Decision:** the existing demo plan's operator message "Please move slightly left" is a navigation
  instruction; the script uses "Hello, I can see your camera now." instead.

## Task 7 — Housekeeping (`docs/status-refresh`, this branch)

Files: `PROJECT_STATUS.md` (dated note only, body unchanged), `AGENTS.md` (Flutter is the mobile
target, Expo is legacy), `docs/overnight-2026-11-18-report.md`. The course brief and team documents
were not copied, as you asked.

---

## Recommended merge order

1. `ci/backend-tests`: CI first, so the following PRs get checked
2. `fix/flutter-livekit-roomoptions`: small, independent
3. `feat/benchmarks`: harness + mock baseline
4. `test/core-hardening`: then re-run `python -m benchmarks.run --providers mock` and commit the
   refreshed baseline (time retrieval 75% → 100%)
5. `feat/bonus-b01-alerts`: proposed feature; needs team approval of the API first
6. `docs/deliverables-draft`
7. `docs/status-refresh`

Merged in this order locally: no conflicts, **1158 passed / 57 skipped**.

## Your morning checklist

- Open the 7 PRs above; check that the two new workflows run green on GitHub.
- Decide on D9 (keep or delete Q&A history on session delete).
- Approve or reject the proposed B-01 alert API.
- Correct `team-responsibilities-draft.md`.

## Remaining phone-only steps (`docs/b3-first-real-video-test.md`)

1. Temporarily enable streaming in your local `.env` only (sections A–D), restart the backend, check
   `GET /capabilities` and the publisher token.
2. Dashboard dev server, then Session Viewer (section E).
3. Phone: consent, then the live stream; confirm video on the dashboard (section F).
4. Roll back: `MEDIA_STREAMING_ENABLED=false`, restart, confirm 503 on token.
5. Then: real-model benchmark (`docs/results/README.md`) and the tester feedback sessions.
