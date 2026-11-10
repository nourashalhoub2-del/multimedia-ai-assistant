# Target Workflow Gap Analysis

| Field | Value |
|-------|-------|
| **Date** | 2026-11-09 |
| **Author** | Member 3 (backend), with a read-only review of frontend code |
| **Scope** | The 8-step target workflow compared with the available requirements and the current code |
| **Status values** | `VERIFIED COMPLETE`, `PARTIAL`, `NOT STARTED`, `BLOCKED`, `NOT VERIFIED` (as in `PROJECT_STATUS.md`) |

## 1. Requirement sources and their limits

The **official** sources are still missing from the worktree and from every Git ref:
- the university brief;
- `Multimedia_AI_Assistant_Unified_Team_Document_v2`;
- the 74-task plan;
- the 35-capability list (see `PROJECT_STATUS.md` §1).

The remote branches `origin/feature/image-processing`, `origin/feature/backend-ai` and `origin/main` contain only the 2026-11-03 scaffold commit, with no vision code. The comparison below therefore uses only:

- `AGENTS.md`: architecture, the no-face-recognition rule, never claiming a route is safe, never committing private images or model weights;
- `docs/api-contract.md` v0.1.0 (draft) and `docs/session-auth-contract.md` 0.2.0-proposed;
- `docs/vlm-adapter-design.md`;
- `PROJECT_STATUS.md`: the required stack (OpenCV, YOLO, PaddleOCR, OpenCLIP, pgvector, a local/LAN VLM on an 8 GB laptop, faster-whisper, Piper, self-hosted LiveKit, Flutter);
- the code.

**The target workflow is treated as a desired user experience, not as an approved requirement.** Where it goes beyond the available sources, that is marked as needing approval.

## 2. Step-by-step comparison

| # | Target step | Requirement status | Current code (evidence) | Status | Missing dependencies |
|---|---|---|---|---|---|
| 1 | Point the phone at real objects, doors, labels, signs | Required (camera, LiveKit, OpenCV/YOLO/PaddleOCR) | Flutter: consent-gated **local-only** preview (Codex; APK/device NOT VERIFIED). Backend: no frame path; `/frames/process` deliberately absent; `MEDIA_STREAMING_ENABLED=false`. Vision: `mock_processor` only. | PARTIAL (local preview only) | Self-hosted LiveKit runtime, plus approval to start Docker and pull images; Flutter publisher; backend LiveKit consumer/frame sampler (protected, D12); real OpenCV quality step plus YOLO plus PaddleOCR (Member 2; dependency and model approval) |
| 2 | Ask a **spoken** question in English or Arabic (French if approved) | Contract §1.4: `en` **plus one** additional language, `fr` **or** `ar`, **TBD**. Speech: faster-whisper required. | Schema accepts `en`/`fr`/`ar`; the mock VLM returns `422 unsupported_language` for `ar`/`fr` (probe confirmed). Flutter UI is localized en/ar, but there is no microphone or STT. Backend has no STT. | NOT STARTED (speech); BLOCKED (language decision) | **Decision: approve `ar` as the second language; `fr` only if the brief requires it.** faster-whisper dependency and model-weight approval (weights not committed, AGENTS rule 7); microphone consent already modelled (`consent.microphone`) |
| 3 | Evidence-grounded **spoken** answer in the same language | Required (grounded answers, uncertainty, Piper TTS) | Grounding works for the mock only, in English. No real VLM (factory accepts `mock` only). No TTS anywhere. | PARTIAL (mock, English) | VLM model selection that fits an 8 GB laptop and supports the approved language (M3-05); Piper plus an Arabic voice (verify availability and licence); real OCR evidence first |
| 4 | Ask **where/when** a previously observed sign or object was seen | Partly covered: `EvidenceRef.captured_at`, `/frames`, `/history`; retrieval and CLIP ranking listed (M2-09). "Where" (location) appears in no source. | *Fixed this increment:* the mock answered "When did you see the EXIT sign?" with a **different** sign ("ROOM 204") at **low** uncertainty. It now answers from the named sign's capture time, says it cannot tell *where*, and gives high uncertainty when the named thing was not seen (`tests/test_vlm_mock_grounding.py`). Retrieval is limited to the **20 most recent frames**, in-memory. | PARTIAL (mock, 20-frame window) | Real ingestion; PostgreSQL + pgvector (approval) plus OpenCLIP/text retrieval over the session (Member 2); retention policy (R1–R5) bounding how long "previously seen" lasts. **"Where" needs a definition** (frame position? room? none; GPS would add a new consent type) |
| 5 | Uncertainty response when evidence is insufficient | Required (contract §2.6, VLM design §7) | Mock: empty, low-confidence, no-match and (now) unseen-named-thing cases give medium/high uncertainty; safety-claim filter present. | PARTIAL (mock) | Calibration against real OCR/VLM confidences; evaluation (step 8) |
| 6 | Accessible "Thinking…" state while processing | UI accessibility required; no specific requirement found | Flutter: no question UI yet. Backend `POST /questions` is synchronous and needs no protocol change for a client-side busy state. | NOT STARTED (frontend) | Flutter question UI (Codex): announce the state through a semantics live region, avoid repeating announcements, and offer a cancel option. Backend: latency budget (M3-07) |
| 7 | Adaptive camera resolution/bitrate to minimise packet loss | Not in the available sources (an implied LiveKit capability) | None. The backend token service has no media-quality role. | NOT STARTED | LiveKit runtime; Flutter publisher with simulcast/dynacast/adaptive stream (client SDK features; Codex); TURN/UDP plan; measurement on the reference network (packet loss, RTT) before any claim; backend sampler must subscribe to an appropriate layer |
| 8 | Repeatable evaluation with consented real-world sign photographs | Not in the available sources. Constrained by AGENTS rule 7 (no private images in git) and the no-face-recognition rule | None (no harness, dataset or metrics) | NOT STARTED | Consent form and ethics approval; storage **outside git** (or gitignored) with a manifest of checksums and labels only; face/person blurring or exclusion policy; ground-truth labels in en/ar; metrics (OCR CER, answer accuracy, uncertainty calibration, latency); needs real OCR/VLM first |

## 3. Defect fixed this increment (in scope: M3-02 mock grounding)

`MockVlmProvider._try_ocr_answer` treated every OCR line as an equal match when a question had reading intent, so the newest frame won. The rules now are:

1. A sign or object the question names, matched as a whole word, outranks generic matches.
2. For "when"/"where" questions, only the named thing may answer, using its most recent sighting.
3. "Where" answers never imply a location: at best `medium`, with `reason_code: "location_unknown"`.
4. An unseen named thing gives `high` uncertainty.

Times are stated in UTC (`10:00 UTC`); the user's time zone is not known (open item).

**This is mock behaviour.** It does not complete step 4: there is no real evidence, no retrieval beyond 20 frames and no persistence.

## 4. Dependency chain in roadmap order

From `PROJECT_STATUS.md` §15: session/consent → camera preview → LiveKit → protected sampling → vision → retrieval/VLM → speech → dashboard.

| Order | Work item | Owner | Blocked by | Unblocks steps |
|---|---|---|---|---|
| 1 | Session auth, consent, revocation design | M3 | **Team approval** of contract D1–D21 | all |
| 2 | Flutter consent and local preview | Codex | APK packaging; device check on the Samsung A51 | 1 |
| 3 | Self-hosted LiveKit runtime and real-server checks (room control §7, generation §7) | M3 + team | **User approval:** start Docker, pull the LiveKit image (~0.1–0.2 GB est.) | 1, 7 |
| 4 | Flutter LiveKit publisher (adaptive layers) and dashboard viewer pairing (D2) | Codex | 3, D2 | 1, 7 |
| 5 | Protected backend frame sampler (worker-only, no public upload, D12) | M3 | 3, D12, retention R1–R5 | 1, 4 |
| 6 | PostgreSQL + pgvector persistence | M3 + M2 | **User approval** (container), P1 driver, P2 migrations | 4, 8 |
| 7 | OpenCV/YOLO/PaddleOCR evidence | M2 | Dependency and model approval; 5 | 1, 3, 4, 5 |
| 8 | Retrieval (OpenCLIP/pgvector) and real VLM (M3-05) | M2 + M3 | 6, 7, model choice for the 8 GB laptop, language decision | 3, 4, 5 |
| 9 | faster-whisper STT and Piper TTS | M3 (backend), Codex (client) | Language decision, dependency and model-weight approval | 2, 3 |
| 10 | Flutter question UI with accessible "Thinking…" | Codex | Approved contract (already usable against the mock) | 6 |
| 11 | Evaluation harness and consented dataset | Team | Ethics/consent process, 7–9 | 5, 8 |

Media streaming stays disabled throughout items 1–5, until session security, consent, server-side revocation (verified on a real server) and infrastructure requirements are all satisfied.

## 5. Decisions needed (none of these can be inferred from the code)

| ID | Decision | Recommendation |
|---|---|---|
| L1 | Second demo language | Approve `ar` (it matches the Flutter UI). Add `fr` only if the official brief requires it. |
| L2 | Mock answers for `ar` before the real VLM | Keep 422 (honest). Alternatively, fixed Arabic templates reviewed by a native speaker. |
| W1 | Meaning of "where was X seen" | Define it as *when, and in which camera frame* (no location). Real location would need a new consent type and is not recommended. |
| W2 | Time phrasing in answers | Relative ("2 minutes ago") or local-time; it needs the client time zone (a new optional request field, which is a contract change) |
| E1 | Evaluation dataset consent and storage | Consent form, storage outside git, manifest-only in the repo, face exclusion or blurring |
| Q1 | Adaptive bitrate acceptance criteria | Target packet-loss and latency numbers measured on the reference network |
| Plus | Earlier pending items | D1–D21, P1/P2/P6, R1–R5, and the Docker/PostgreSQL/LiveKit approvals |

## 6. Next mandatory backend task (roadmap order)

**Item 3: self-hosted LiveKit runtime verification.** It needs **user approval** to start Docker and pull the image. Until then, no backend item further down the order can be completed honestly. Items 5–9 all depend on real media or on approvals.

Backend work that can proceed in parallel without infrastructure:
- the L1/W1 decision write-ups;
- the faster-whisper/Piper adapter interfaces, mirroring the VLM adapter (ports plus deterministic fakes, no models), **only if** the team agrees this does not displace item 3.
