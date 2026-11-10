# Development Task List

Unified implementation order for the Multimedia AI Assistant ($0 software; local/open-source inference; self-hosted LiveKit on LAN). Tasks are grouped into **four weeks** matching the approved sprint schedule (Week 1–4) without changing sprint deadlines.

**Repository baseline (`develop`):** FastAPI foundation, health/questions/frames/history/LiveKit token APIs, evidence schemas, `SessionStore`/`MemoryStore`, `MockVlmProvider`, `MockVisionProcessor`, VLM adapter design, API contract draft, 43 backend tests — **partial core backend complete**; mobile, dashboard, PostgreSQL vision pipeline, real VLM, speech services, and stream consumer **pending**.

**Status tags used in descriptions:** **Completed** | **Partial** | **Pending**

**Capability references:** Use the official names and numbers in § [Capability coverage index](#capability-coverage-index-all-35) only (e.g. capability **15** = Speech-to-Text Conversion, not “session storage”).

### Cross-cutting policies (planning — team approval where noted)

- **Privacy gate:** Consent UI, recording indicators, retention/deletion policy, and enforcement hooks must be **designed and implemented before** any task persists camera frames, microphone audio, or vision-derived images (tasks **15–16** block **24, 27, 29**).
- **API security:** Public routes must use **session-bound credentials** (e.g. issue `session_token` JWT at session start). **`session_id` alone must not authorize** access to another session’s frames, history, or tokens — **team approval** on auth scheme (task **1**, **67**).
- **Production VLM failures:** When evidence is insufficient or the VLM is unavailable, respond with **`uncertainty` + honest `answer_text`** (contract §2.6). **Never** return fabricated visual claims or **mock-template answers** when `APP_ENV=production` or `VLM_PROVIDER≠mock` (task **65**, **48**).
- **LAN vs remote:** **Primary demo = same LAN** (Wi‑Fi/Ethernet, no NAT traversal). **Remote across networks** requires **team-approved** free approach (self-hosted TURN on LAN edge, VPN, or manual port-forward) — not assumed $0 on arbitrary cellular↔home networks (tasks **14**, **53**).
- **YOLO license:** Document **YOLOv8n (Ultralytics AGPL-3.0)** vs **YOLOX (Apache-2.0)** and **verify checkpoint licenses** before shipping weights in repo (task **19** — **team approval**).
- **Arabic “complete support”:** Do not claim full **Arabic Voice Interaction (17)** until **measured** Arabic OCR, Whisper/faster-whisper AR, and Piper AR voice (existence + license + quality) pass defined thresholds (tasks **21**, **33**, **34**, **47**, **57–58**).
- **VLM benchmarks:** Task **64** records per model: **version, quantization, runtime, hardware, peak RAM, latency p50/p95, quality rubric**.
- **LiveKit operator:** Token grants must allow **`can_publish_data`** (and RPC) while **`can_publish=False`** for audio/video — **verify against LiveKit SDK** after implementation (task **28**).

---

## Phase 1 – Foundations (Week 1 — Foundation and contracts)

1. **Workshop and contract alignment**
   Description: **Partial.** Run workshop on `docs/api-contract.md` (session IDs, errors, languages, LiveKit room `assist-{session_id}`, evidence types). Update contract status to reflect implemented routes; add free-stack appendix (local models, Piper, faster-whisper, self-hosted LiveKit, `operator` role for dashboard data publish). Add **session-bound API authentication** (e.g. `Authorization: Bearer <session_token>`) and document that **`session_id` in JSON/query is not sufficient** for authorization. Purpose: **Backend API Integration (30)**, **User Permissions Management (32)**. Expected result: approved contract v0.1+ on `develop`. **Team approval:** auth mechanism and token issuance flow.

2. **Free-stack architecture baseline**
   Description: **Completed (documentation).** Maintain `docs/architecture/*` (workflow, models, matrix, hardware, testing). Purpose: $0 path documented. Expected result: team agrees no paid inference APIs on critical path.

3. **Repository and environment layout**
   Description: **Partial.** Backend layout exists; add `frontend/mobile` (Flutter), `frontend/dashboard` (Vite), `database/migrations`, vision worker package paths as empty or scaffold only. Purpose: reproducible dev setup. Expected result: README/run instructions for API, DB, LiveKit LAN.

4. **PostgreSQL and pgvector provisioning**
   Description: **Pending.** Install local PostgreSQL with pgvector extension; migration tool aligned with evidence schema. **Do not store user media until privacy gate (task 15) is enforced.** Purpose: **Database Management (31)**, **Data Storage and Retrieval (33)**, **Vector-Based Search (11)**, **Semantic Image Search (10)**. Expected result: database accepts first migration.

5. **FastAPI application foundation**
   Description: **Completed.** App entry, CORS, settings, centralized errors (422/400/503/500), OpenAPI. Purpose: **Backend API Integration (30)**. Expected result: health check operational (already on `develop`).

6. **Evidence and API Pydantic schemas**
   Description: **Completed.** `FrameEvidence`, `OcrLine`, `BoundingBox`, `ObjectDetection`, `EvidenceRef`, `Uncertainty`, questions/frames/history/livekit schemas; UTC validation. Purpose: **Artificial Intelligence (AI) (1)**, **AI-Powered Image Analysis (12)**, **Data Storage and Retrieval (33)** interoperability. Expected result: schema tests pass.

7. **Session storage protocol and in-memory store**
   Description: **Completed.** `SessionStore`, `MemoryStore`, pagination, `list_recent_frame_evidence`. Purpose: **Data Storage and Retrieval (33)** in dev/tests until Postgres adapter; isolation tests do not replace API auth (**User Permissions Management (32)**). Expected result: unit tests pass.

8. **VLM provider interface and mock provider**
   Description: **Completed.** `VlmProvider`, `MockVlmProvider`, factory (`VLM_PROVIDER=mock`), design doc. Purpose: **Artificial Intelligence (AI) (1)** dev/tests and **Real-Time AI Response Generation (14)** path without GPU. **Mock output is for non-production only** (see cross-cutting policies). Expected result: mock tests pass; swap-ready for local VLMs.

9. **Mock vision processor**
   Description: **Completed.** `VisionProcessor` mock for dev/tests. Purpose: unblock **Backend API Integration (30)** before real **Computer Vision (2)** pipeline. Expected result: produces valid `FrameEvidence`.

10. **Questions, frames, and history HTTP APIs**
    Description: **Completed (auth gap).** `POST /questions`, `GET /frames`, `GET /history` wired to store + mock VLM. Purpose: **Backend API Integration (30)** and **Data Storage and Retrieval (33)**. **Pending:** enforce session-bound auth so arbitrary `session_id` cannot read other sessions (**User Permissions Management (32)**). Expected result: integration tests pass; auth tests added when implemented.

11. **LiveKit JWT token endpoint**
    Description: **Completed (partial grants).** `POST /api/v1/livekit/token` with publisher/viewer; real JWT when env set; 503 otherwise. Purpose: **Live Camera Streaming (20)** and **User Permissions Management (32)**. Issue tokens only to clients that prove session authorization (same mechanism as task **1**). Expected result: token tests pass. **Pending:** `operator` role for **two-way desktop-to-mobile communication (26)** with verified data-only publish (task **28**).

12. **Flutter mobile application bootstrap**
    Description: **Pending.** Create Flutter project with accessibility foundations (screen reader labels). Purpose: **Mobile Application Development (27)**. Expected result: runnable shell on device/emulator (no streaming until consent task **15**).

13. **Vite React dashboard bootstrap**
    Description: **Pending.** Create dashboard with dev server and layout regions (video, Q&A, evidence). Purpose: **Web Dashboard (28)**. Expected result: builds and loads in browser.

14. **Self-hosted LiveKit server (LAN)**
    Description: **Pending.** Deploy LiveKit OSS on **same LAN** as demo devices; configure `LIVEKIT_*` in `.env.example`. Purpose: **Live Camera Streaming (20)**, **Cloud and Local Server Communication (23)** on LAN (self-hosted, $0). **Remote Device Connectivity (24)** across different networks is **out of MVP scope** unless team approves free TURN/VPN (see task **53**). No custom RTP/RTCP stack. Expected result: phone and laptop join room on LAN.

15. **Security and privacy baseline documentation**
    Description: **Partial — prerequisite for media persistence.** Specify and implement: **informed consent** before camera/mic use; **visible recording/streaming indicator**; no face recognition; no safe-navigation claims; secrets in env only; **retention TTL and deletion** aligned with task **66**. Purpose: **User Permissions Management (32)** and privacy law-of-project. Expected result: mobile cannot call frame ingest or LiveKit publish until consent flag is true; documented operator responsibilities.

16. **Week 1 gate deliverable**
    Description: **Partial.** Contract on `develop`; health + core APIs live; mobile/dashboard shells + DB migrate; mock VLM designed; **privacy/consent design approved**; **API auth approach drafted**. Expected result: all components can mock against contract (per sprint W1 gate) without storing real user media yet.

---

## Phase 2 – Core Implementation (Week 2 — Core features and first integration)

17. **OpenCV preprocessing module**
    Description: **Pending.** Blur/dark detection, resize, orientation normalization. **Requires consent gate (task 15).** Purpose: **Computer Vision (2)** and **Real-Time Video Processing (21)**. Expected result: reject poor frames; normalized image for detectors.

18. **Frame quality scoring and deduplication**
    Description: **Pending.** Sharpness metrics + perceptual hash/histogram dedup. Purpose: **Automated Image and Video Analysis (13)** and **Image Similarity Detection (6)** preprocessing. Expected result: duplicate frames not stored.

19. **YOLO / YOLOX object detection integration**
    Description: **Pending.** Integrate **YOLOv8n** (primary; **Ultralytics AGPL-3.0** — verify commercial/course use) and evaluate **YOLOX-Nano** (secondary; **Apache-2.0**). **Document chosen checkpoint names, licenses, and attribution.** Output contract `detections[]`. Purpose: **Real-Time Object Detection (3)**, **Image Recognition (4)**, **AI-Powered Image Analysis (12)**. Expected result: labels on test images; **signed license decision in repo docs**. **Team approval:** AGPL vs Apache trade-off.

20. **PaddleOCR English pipeline**
    Description: **Pending.** English text extraction with confidence and boxes into `OcrLine`. Purpose: **Optical Character Recognition (OCR) (7)**. Expected result: EN sign readable in `FrameEvidence` with measured CER on fixture set.

21. **PaddleOCR Arabic pipeline**
    Description: **Pending.** Arabic recognition models; same schema. Purpose: **Arabic Text Recognition (8)**. Expected result: Arabic fixtures pass **defined accuracy threshold** before any claim of **Arabic Voice Interaction (17)**. Record model version and license.

22. **OpenCLIP / CLIP embedding generation**
    Description: **Pending.** **OpenCLIP ViT-B-32** (primary) embeddings per frame. Purpose: **Image Similarity Detection (6)**, **Semantic Image Search (10)**, **Vector-Based Search (11)**. Expected result: fixed-dimension vector stored with frame row.

23. **`process_frame()` unified vision interface**
    Description: **Pending.** Single callable: bytes + session → `FrameEvidence`. Purpose: **AI-Powered Image Analysis (12)** worker integration. Expected result: deterministic JSON matching contract §2.4.

24. **Frame metadata persistence**
    Description: **Pending.** Insert frames, OCR, detections, embedding id, optional file ref (not exposed in public API) **only after consent (task 15)**. Purpose: **Data Storage and Retrieval (33)**. Expected result: `frame_id` returned on insert.

25. **Postgres-backed session store adapter**
    Description: **Pending.** Implement `SessionStore` over PostgreSQL (replace `MemoryStore` in production path, keep memory for tests). Purpose: **Database Management (31)** and **Data Storage and Retrieval (33)** at scale. Expected result: existing API tests pass against adapter or parallel test suite.

26. **Internal frame ingest route (authenticated)**
    Description: **Pending.** `POST /api/v1/frames/process` per contract §4.5 with **mandatory** internal authentication (`X-Internal-Api-Key` or mTLS) — **401 without valid credential**. Purpose: **Real-Time Video Processing (21)** worker callback. Expected result: frame appears in `GET /frames` only for authorized worker; unauthenticated requests rejected.

27. **LiveKit stream consumer / frame sampler**
    Description: **Pending.** Server-side subscription or egress sampling at 1–3 Hz → `process_frame()` only when session consent active. Purpose: **Automated Image and Video Analysis (13)** and **Real-Time Video Processing (21)**. Expected result: at least one stored frame per consented live session.

28. **Extend and verify LiveKit token grants for bidirectional data**
    Description: **Partial.** Today `viewer` lacks `can_publish_data`. Add **`operator`** (or equivalent) with **`can_publish_data=True`**, **`can_publish=False`** (no camera/microphone tracks), **`can_subscribe=True`**. Purpose: **two-way desktop-to-mobile communication (26)** and **User Permissions Management (32)**. Expected result: automated test or checklist proving dashboard **cannot** publish video/audio tracks but **can** `publishData`/RPC; mobile publisher unchanged.

29. **Flutter LiveKit publisher**
    Description: **Pending.** After consent (task **15**), camera + microphone publish using `livekit_client`; token from authorized API. Purpose: **Live Camera Streaming (20)**, **Real-Time Audio Processing (18)**, **two-way mobile-to-desktop communication (25)**. Expected result: dashboard receives A/V on LAN test room.

30. **Dashboard LiveKit subscriber**
    Description: **Pending.** `livekit-client` subscribe to mobile tracks; connection status UI. Purpose: **Live Monitoring (29)**. Expected result: video panel shows phone stream on LAN.

31. **Flutter HTTP client for questions, frames, history**
    Description: **Pending.** Call existing APIs with **session-bound auth header** + `session_id` consistency checks. Purpose: **Backend API Integration (30)**. Expected result: JSON displayed in app; 401 when token does not match session.

32. **Dashboard Q&A and frames panels**
    Description: **Pending.** Poll or refresh `GET /history` and `GET /frames`; show OCR/detection previews. Purpose: **Optical Character Recognition (OCR) (7)**, **Arabic Text Recognition (8)**, **Live Camera Streaming (20)** metadata UX. Expected result: timeline updates after processing.

33. **faster-whisper speech-to-text service**
    Description: **Pending.** Local **faster-whisper** (`tiny`/`base`/`small` — evaluate EN and AR with **WER logs** per model size). Backend endpoint or on-device Flutter path. Purpose: **Speech-to-Text Conversion (15)** and **Voice Commands (19)**. Expected result: audio → text for `POST /questions`; AR metrics stored before claiming capability **17**.

34. **Piper text-to-speech service**
    Description: **Pending.** Local **Piper** with English voices; **test Arabic voice model availability, license, and MOS/listening checklist** before AR demo claims. ElevenLabs **not used** (reference only). Purpose: **Text-to-Speech Conversion (16)**. Expected result: WAV/stream from answer text; AR path flagged **experimental** until tests pass.

35. **Flutter speech capture and answer playback**
    Description: **Pending.** Record question; play Piper audio or fallback on-device TTS if Piper unavailable. Purpose: **Speech-to-Text Conversion (15)** + **Text-to-Speech Conversion (16)** UX (Week 2 gate may use **mock VLM** in dev only). Expected result: voice round-trip with mock VLM in test environment.

36. **Wire questions API to real vision output (still mock VLM)**
    Description: **Partial.** API accepts evidence from memory/Postgres once pipeline feeds store; **MockVlmProvider** remains default. Purpose: integration before real VLM. Expected result: W2 gate — frame with OCR/YOLO + mock answer + voice.

37. **LiveKit data messages — mobile to desktop**
    Description: **Pending.** Publish session events, question_submitted notifications via `publishData`. Purpose: **Real-Time Notifications and Updates (22)** and **Two-way mobile-to-desktop communication (25)**. Expected result: dashboard receives events.

38. **Background job scheduler for frame worker**
    Description: **Pending.** APScheduler or queue worker for ingest jobs. Purpose: **Background Task Scheduling (34)**. Expected result: worker runs without blocking API.

39. **Week 2 gate deliverable**
    Description: **Partial.** Token live; video publishes; ≥1 frame with OCR/YOLO JSON; question round-trip with mock VLM and speech path started. Expected result: per sprint W2 gate.

---

## Phase 3 – AI Integration & Complete Workflow (Week 3 — AI integration and complete workflow)

40. **Semantic retrieval and pgvector queries**
    Description: **Pending.** Time-window + cosine similarity search; expose via storage layer to question service. Purpose: **Semantic Image Search (10)**, **Vector-Based Search (11)**, **Data Storage and Retrieval (33)** for historical questions. Expected result: ranked frames with `relevance_score`.

41. **Image similarity detection in pipeline**
    Description: **Pending.** CLIP similarity vs recent/historical frames; flag near-duplicates and support “seen before” queries. Purpose: **Image Similarity Detection (6)**. Expected result: similarity threshold documented with test images.

42. **Local SmolVLM-256M-Instruct provider**
    Description: **Pending.** Add `VlmProvider` implementation using local quantized weights; OCR JSON + optional one low-res image in prompt. Purpose: **Image Understanding (5)**, **Real-Time AI Response Generation (14)**, **Local AI Model Execution (35)** on 8 GB laptop. Expected result: factory key e.g. `local_smol`; grounding tests; no fabricated answers when evidence weak.

43. **Evaluate Moondream 0.5B locally**
    Description: **Pending.** Secondary `VlmProvider` or benchmark harness comparing SmolVLM vs **Moondream 0.5B** on same fixtures. Purpose: model evaluation (not removed from scope). Expected result: latency/quality log; pick secondary fallback.

44. **LAN Ollama provider for Qwen-VL family**
    Description: **Pending.** OpenAI-compatible client to LAN Ollama running **Qwen2.5-VL-3B** and/or **Qwen3-VL-2B** (primary quality path); document **Moondream 2B**, **SmolVLM 2B**, **Qwen3-VL-4B**, **Qwen3-VL-8B** as evaluated on stronger PC only. Purpose: **Image Understanding (5)**; supports **Arabic Voice Interaction (17)** only when AR speech/OCR gates pass. Expected result: `VLM_PROVIDER=lan_ollama` without paid APIs.

45. **Sequential inference orchestration**
    Description: **Pending.** Mutex/queue so YOLO, OCR, CLIP, VLM, Whisper do not peak RAM together on 8 GB. Purpose: **Local AI Model Execution (35)**. Expected result: no OOM during demo script.

46. **NLP question routing (rules + retrieval)**
    Description: **Partial.** Mock VLM uses keywords; extend router for sign/object/historical intents before VLM call. Purpose: **Natural Language Processing (NLP) (9)**. Expected result: retrieval params adapt to question type.

47. **Arabic voice interaction path**
    Description: **Pending.** End-to-end AR only after **task 21, 33, 34** benchmarks pass: PaddleOCR AR + faster-whisper AR + Piper AR (if licensed/available) + Qwen-VL on LAN for answers. Purpose: **Arabic Voice Interaction (17)**. Expected result: pass/fail matrix published; if any leg fails, demo states **partial Arabic support** explicitly.

48. **Real-time AI response generation (production path)**
    Description: **Partial.** `POST /questions` exists; connect real `VlmProvider`, always return **`uncertainty`**; on weak evidence use **high uncertainty honest messages**, never fabricated visuals (not mock templates). Purpose: **Real-Time AI Response Generation (14)**. Expected result: non-mock answers with real evidence on integration branch.

49. **AI-powered image analysis consolidation**
    Description: **Pending.** Ensure each answer cites structured YOLO+OCR+CLIP+VLM path. Purpose: **AI-Powered Image Analysis (12)**. Expected result: `evidence_refs` match stored frames.

50. **Flutter conversation history UI**
    Description: **Pending.** Display past Q&A from `GET /history`. Purpose: **Data Storage and Retrieval (33)** UX. Expected result: history list with uncertainty and evidence snippets.

51. **Dashboard bidirectional messaging to phone**
    Description: **Pending.** Operator sends text/commands via LiveKit data/RPC via **`operator`** token (task **28**); optional relay through backend WebSocket if needed. Purpose: **Two-way desktop-to-mobile communication (26)**, **Real-Time Notifications and Updates (22)**. Expected result: phone shows operator message during stream; operator cannot publish A/V.

52. **Real-time notifications on both clients**
    Description: **Pending.** Processing complete, new answer, connection loss. Purpose: **Real-Time Notifications and Updates (22)**. Expected result: user-notifiable events without paid push services.

53. **LAN and remote connectivity documentation**
    Description: **Pending.** Document **LAN MVP**: same subnet, self-hosted LiveKit URL, firewall rules, free **$0** scope. Document **Remote Device Connectivity (24)** separately: crossing NAT/cellular requires **self-hosted TURN** (CPU/bandwidth cost, still $0 software) or **VPN** — list limitations (latency, setup). Purpose: **Cloud and Local Server Communication (23)** vs **Remote Device Connectivity (24)**. Expected result: reconnect after brief LAN drop (test T17); remote path only if team approves infra.

54. **Multilingual answer policy in API**
    Description: **Partial.** Mock currently EN-only with 422 for other languages; **relax Arabic only after** tasks **21**, **33**, **34**, **47** benchmarks pass. Purpose: contract §1.4 and honest **Arabic Voice Interaction (17)** claims. Expected result: agreed second language demo works or API returns explicit “Arabic path not certified” messaging.

55. **Week 3 gate deliverable**
    Description: **Pending.** E2E: voice question → retrieval → local/LAN VLM → Piper → spoken grounded answer with evidence; dashboard timeline. Expected result: per sprint W3 gate (free-stack variant: no hosted HF).

---

## Phase 4 – Final Integration, Testing, Performance & Demo (Week 4 — Testing, security, presentation)

56. **Integration test suite expansion**
    Description: **Partial (43 backend tests).** Add vision, STT/TTS, LiveKit, Postgres, VLM markers (`@gpu`, `@lan`). Purpose: automated regression. Expected result: CI runs mock path always.

57. **Object detection and OCR regression tests**
    Description: **Pending.** EN/AR fixtures; YOLO label assertions. Purpose: T01–T03 in test plan. Expected result: repeatable pass on sample assets.

58. **Speech pipeline tests**
    Description: **Pending.** faster-whisper and Piper golden files EN/AR. Purpose: T07–T10. Expected result: audio round-trip measurable.

59. **Semantic search and historical question tests**
    Description: **Pending.** pgvector retrieval integration. Purpose: T06, T12. Expected result: historical question uses older `frame_id`.

60. **Bidirectional communication tests**
    Description: **Pending.** Data/RPC echo phone↔dashboard. Purpose: T13–T14. Expected result: manual + automated smoke.

61. **Session isolation and permissions tests**
    Description: **Partial.** Store/API isolation tested; extend to DB, **session-bound API tokens**, and LiveKit roles (`publisher` vs `operator` vs `viewer`). Purpose: T15–T16 and **User Permissions Management (32)**. Expected result: cross-session leakage absent; `session_id` alone cannot access another session.

62. **Network interruption and reconnection tests**
    Description: **Pending.** Purpose: T17. Expected result: documented behavior.

63. **CPU and memory profiling**
    Description: **Pending.** Log stage timings and RSS on 8 GB laptop. Purpose: T18–T19; hardware doc validation. Expected result: honest latency table (no unverified “real-time” claims).

64. **VLM model evaluation report**
    Description: **Pending.** Benchmark **every** listed VLM (SmolVLM-256M, Moondream 0.5B/2B, SmolVLM 2B, Qwen2.5-VL-3B, Qwen3-VL 2B/4B/8B) on fixed image/question set. **Per model record:** exact **model version/revision**, **quantization** (e.g. Q4_K_M), **runtime** (transformers/llama.cpp/Ollama), **hardware**, **peak RAM**, **latency p50/p95**, **answer quality rubric** (grounding, hallucination flags), **license**. Purpose: **Image Understanding (5)** and **Local AI Model Execution (35)**. Expected result: `ai-model-comparison.md` updated with measurement table.

65. **Failure modes and degraded operation**
    Description: **Pending.** VLM timeout/unavailable → **503** or **200 with high `uncertainty`** and honest `answer_text` (never mock rule templates in production). Empty evidence → high uncertainty per contract. Piper down → text-only response field. LiveKit down → HTTP-only Q&A. Purpose: safe degradation. Expected result: tests for empty evidence, timeout, offline VLM without fabricated scene descriptions.

66. **Data retention and deletion**
    Description: **Pending.** TTL job or `DELETE` session API; enforce consent and operator policy from task **15**. Purpose: **Data Storage and Retrieval (33)** privacy. Expected result: demo of data removal; no frames retained after delete for that session.

67. **JWT and API security hardening**
    Description: **Partial.** LiveKit JWT done; **mandatory** internal ingest auth (task **26**); implement **session-scoped API tokens** binding client to `session_id`; reject cross-session reads/writes. Purpose: **User Permissions Management (32)**. Expected result: no secrets in git; automated tests prove wrong token → 401/403. **Team approval:** token format and refresh policy.

68. **End-to-end demonstration script**
    Description: **Pending.** Execute `testing-and-demo-plan.md` on LAN. Purpose: course presentation. Expected result: 5-minute reproducible demo.

69. **Documentation and contract version bump**
    Description: **Partial.** Merge implementation status into contract; user-facing setup for Flutter, dashboard, LAN LiveKit, models. Expected result: new developer can run full stack.

70. **Week 4 gate and release preparation**
    Description: **Pending.** Integration branch merged to `develop`; buffer for LiveKit/VLM issues per sprint. Expected result: sprint W4 deliverables complete.

---

## Optional Advanced — STAR (non-blocking core MVP)

71. **Scene graph builder from YOLO and OCR**
    Description: **Pending (optional).** Build spatial graph JSON from detections + text boxes. Purpose: advanced accessibility reasoning. Expected result: graph per frame.

72. **Graph persistence and temporal diff**
    Description: **Pending (optional).** Store graph JSONB; diff between frames. Purpose: “what changed” questions. Expected result: change summary structure.

73. **Graph query and API routes**
    Description: **Pending (optional).** Extend question routing with subgraph retrieval; `GET` graph endpoint. Purpose: relational Q&A beyond flat VLM. Expected result: one relational demo question.

74. **Dashboard scene graph visualization**
    Description: **Pending (optional).** Visual graph panel linked to answers. Purpose: WOW demo. Expected result: highlight nodes referenced in `evidence_refs` or node refs.

---

## Capability coverage index (all 35)

Official capability names (use verbatim in reports and test plans):

| # | Capability | Primary tasks |
|---|------------|---------------|
| 1 | Artificial Intelligence (AI) | 8, 10, 42–49 |
| 2 | Computer Vision | 17–18 |
| 3 | Real-Time Object Detection | 19 |
| 4 | Image Recognition | 19, 42–44 |
| 5 | Image Understanding | 42–44, 64 |
| 6 | Image Similarity Detection | 18, 22, 41 |
| 7 | Optical Character Recognition (OCR) | 20 |
| 8 | Arabic Text Recognition | 21 |
| 9 | Natural Language Processing (NLP) | 46 |
| 10 | Semantic Image Search | 40 |
| 11 | Vector-Based Search | 4, 22, 40 |
| 12 | AI-Powered Image Analysis | 23–24, 49 |
| 13 | Automated Image and Video Analysis | 27 |
| 14 | Real-Time AI Response Generation | 10, 48 |
| 15 | Speech-to-Text Conversion | 33, 35 |
| 16 | Text-to-Speech Conversion | 34, 35 |
| 17 | Arabic Voice Interaction | 21, 33–34, 47 (gated on benchmarks) |
| 18 | Real-Time Audio Processing | 29 |
| 19 | Voice Commands | 33, 35 |
| 20 | Live Camera Streaming | 14, 29 |
| 21 | Real-Time Video Processing | 17–27 |
| 22 | Real-Time Notifications and Updates | 37, 52 |
| 23 | Cloud and Local Server Communication | 14, 53 (LAN self-hosted) |
| 24 | Remote Device Connectivity | 53 (explicit remote/TURN/VPN doc) |
| 25 | Two-way mobile-to-desktop communication | 29, 31, 37 |
| 26 | Two-way desktop-to-mobile communication | 28, 51 |
| 27 | Mobile Application Development | 12, 29–31, 35, 50 |
| 28 | Web Dashboard | 13, 30–32, 51 |
| 29 | Live Monitoring | 30, 32 |
| 30 | Backend API Integration | 5–11 |
| 31 | Database Management | 4, 24–25 |
| 32 | User Permissions Management | 11, 15, 28, 67 |
| 33 | Data Storage and Retrieval | 7, 24–25, 50, 66 |
| 34 | Background Task Scheduling | 38 |
| 35 | Local AI Model Execution | 19–22, 33–34, 42–45, 64 |

---

## Changelog

| Version | Date | Note |
|---------|------|------|
| 0.1.0 | 2026-11-09 | Initial staged plan with member ownership |
| 0.2.0 | 2026-11-09 | Unified task list; Week 1–4 alignment; status on `develop` |
| 0.3.0 | 2026-11-09 | Official 35 capabilities; privacy/auth/VLM/LAN/YOLO/Arabic/benchmark/LiveKit policy corrections |
