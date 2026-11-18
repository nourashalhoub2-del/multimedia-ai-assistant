# ViewSense: presentation outline (DRAFT)

> Draft written 2026-11-18 from the repository state (`develop` @ `ce1900f`). Numbers in
> **[brackets]** are placeholders. Fill them from `docs/results/` after a real-model run.
> Do not present mock-baseline numbers as model results.

Target length is about 12 minutes plus a 5-minute live demo (`demo-script.md`).

---

## 1. Title

- ViewSense: a camera-and-voice assistant for blind and visually impaired users
- Team names (see `team-responsibilities-draft.md`), course, date

## 2. The problem

- Reading signs and labels, knowing what is in front of you, remembering what you passed
- Existing apps are often cloud-only (privacy, cost, connectivity) and can sound confident when they are wrong
- Our goal: honest, grounded answers. When the evidence is missing, the system says so.

## 3. What the user does (workflow)

1. Opens the Flutter app and gives explicit consent (camera / microphone / live stream; media persistence is always off)
2. The phone streams camera video to a laptop on the same LAN (LiveKit)
3. The user asks by voice or text: "What does the sign say?", "Did I pass a bus?"
4. The answer is spoken back with an uncertainty level; an optional operator dashboard can watch and send messages

Source: `docs/architecture/complete-system-workflow.md`

## 4. Architecture (diagram slide)

Describe one left-to-right diagram:

- **Phone (Flutter)**: camera, mic, consent, TTS playback → LiveKit publish + HTTPS API
- **LiveKit OSS server (LAN)**: media relay, session-bound JWT roles (publisher / viewer / operator)
- **FastAPI backend**: sessions and auth → frame sampler → vision pipeline (decode → quality → YOLO → OCR → CLIP) → visual memory → question router → answer provider (grounded / SmolVLM / LAN LLM) → speech (Whisper / Piper)
- **PostgreSQL + pgvector**: session-scoped observations and embeddings (opt-in)
- **Dashboard (React + Vite)**: operator view of video, observations and history

Source: `docs/architecture/free-technology-architecture.md`

## 5. Stack, and why it's free and self-hosted

| Need | Choice | Why |
|---|---|---|
| Mobile | Flutter | One codebase, accessibility widgets |
| Realtime media | LiveKit OSS | Self-hosted WebRTC, JWT room roles |
| API | FastAPI (Python) | Same language as the ML stack |
| Detection | YOLO (ONNX Runtime, CPU) | Runs on an 8 GB laptop |
| OCR | PaddleOCR (EN + AR) | Free, Arabic support |
| Embeddings | OpenCLIP ViT-B-32 | Image similarity / semantic recall |
| Answers | Grounded templates; SmolVLM-256M / LAN LLM opt-in | Small enough for local CPU |
| Speech | faster-whisper (int8), Piper | Offline STT/TTS |
| Storage | PostgreSQL + pgvector | One database for metadata and vectors |

No paid APIs and no cloud inference; everything runs on the LAN.

## 6. Privacy and safety rules (one slide; these are design decisions)

- Explicit per-media consent; nothing is streamed or analysed before consent
- No raw frames stored; only derived evidence (labels, OCR text, embeddings), deleted with the session
- Session-bound credentials; every session route is isolated (another session's token gets 403)
- **No face recognition**
- **Never says "safe to walk" or "clear path"**; safety questions are always declined
- Low evidence means the answer is high uncertainty, never an invented scene

Evidence: `backend/tests/test_session_isolation_matrix.py`, `test_failure_paths_hardening.py`, `test_retention_end_to_end.py`

## 7. What is built (with evidence)

Use `docs/CORE_MVP_EXECUTION_STATUS.md` and state each item's status honestly (VERIFIED / PARTIALLY VERIFIED / NOT VERIFIED):

- Sessions, consent, auth, isolation: automated tests
- Vision pipeline, visual memory, question routing, grounded answers: automated tests (fake models)
- Flutter app: [126] tests; dashboard: [42] tests; backend: [N] tests (CI)
- Real-device streaming: **[pending phone test, `docs/b3-first-real-video-test.md`]**
- Real models: **[pending weights / real benchmark run]**

## 8. Test results: speed

Table from `docs/results/benchmark-real-<date>.md` (Speed section): p50 / p95 per stage, peak RSS, machine specs.
**[Placeholder until a real run exists.]** The mock baseline only shows pipeline overhead.

## 9. Test results: search quality

- Image-anchored semantic retrieval: recall@1 **[x]**, recall@5 **[x]**, MRR **[x]** (real CLIP run)
- Time/label retrieval through the question router: recall@1 **[x]** (no model needed; currently 75% on `develop` and 100% after the `test/core-hardening` routing fix)

## 10. Test results: answer accuracy

- 20-question golden set: grounded-correct, correctly uncertain, wrong, hallucinated
- Show accuracy and hallucination rate for the real answer model **[x]** next to the grounded templates **[100% in the mock baseline]**
- Show one example of a correctly uncertain answer ("What colour is the car?")

## 11. Feedback

- Tester feedback form: `user-feedback-form.md`
- **[Summary of N testers: ease of use, trust in answers, speech clarity]**

## 12. Limitations (be explicit)

- Real-model accuracy and latency on the target laptop: **[state what was or wasn't measured]**
- Arabic: OCR/TTS legs depend on benchmarks; say "partial Arabic support" unless tasks 21/33/34/47 passed
- LAN only; remote/4G is not covered
- Detector misses things; the app says so instead of claiming absence

## 13. Live demo

Follow `demo-script.md` (5 minutes, with a fallback path).

## 14. Lessons learned and next steps

- Honest uncertainty is a feature, not a weakness
- Measure before claiming "real-time"
- Next: real-model benchmark, phone field test, proactive change alerts (B-01, proposed)
