# Feature-to-Technology Matrix

**All 35 capabilities — none omitted.** Task order: see `development-implementation-plan.md`.

Columns: Capability | Technology | Execution | License | Layer | Module/API | Dependencies | Tests | Hardware

| # | Capability | Technology / model | Local / network | License (OSS) | Layer | Module | Dependencies | Test criteria | Hardware |
|---|------------|-------------------|-----------------|---------------|-------|--------|--------------|---------------|----------|
| 1 | Artificial Intelligence (AI) | FastAPI + VLM providers | Local | MIT/BSD | backend | `QuestionService`, `VlmProvider` | Evidence pipeline | E2E grounded answer | Laptop |
| 2 | Computer Vision | OpenCV | Local | Apache-2.0 | vision-worker | `vision/preprocess` | Frames | Blur/dark rejected | Laptop |
| 3 | Real-Time Object Detection | YOLOv8n / YOLOX-Nano | Local | AGPL-3.0 / Apache-2.0 — **verify checkpoint; team approval** | vision-worker | `vision/detect` | OpenCV | Known object in test image | Laptop CPU |
| 4 | Image Recognition | YOLO + VLM | Local | Same | vision + backend | Detections + VLM | Detection JSON | Label in evidence | Laptop/LAN |
| 5 | Image Understanding | SmolVLM-256M + Qwen-VL (LAN) | Local/LAN | Apache/Qwen | backend | `services/vlm/*` | Stored frames | VQA test set | Laptop/LAN |
| 6 | Image Similarity Detection | OpenCLIP cosine | Local | MIT | vision-worker | pgvector similarity | CLIP embed | Dup frames flagged | Laptop |
| 7 | Optical Character Recognition (OCR) | PaddleOCR EN | Local | Apache-2.0 | vision-worker | `vision/ocr` | OpenCV | CER on sample sign | Laptop |
| 8 | Arabic Text Recognition | PaddleOCR AR | Local | Apache-2.0 | vision-worker | Same pipeline | Arabic samples | AR in `ocr_lines` | Laptop |
| 9 | Natural Language Processing (NLP) | Rule router + VLM prompt | Local | — | backend | `QuestionService` | STT text | Intent → retrieval | Laptop |
| 10 | Semantic Image Search | pgvector + CLIP | Local | MIT | database + vision | SQL retrieval | Embeddings | Top-k frame | Laptop + DB |
| 11 | Vector-Based Search | pgvector | Local | PostgreSQL | database | migrations | Embeddings | Query latency | Laptop |
| 12 | AI-Powered Image Analysis | YOLO+OCR+CLIP+VLM | Local/LAN | Mixed OSS | full stack | Pipeline + API | Vision tasks | Composite evidence | Laptop/LAN |
| 13 | Automated Image and Video Analysis | Sampled frames (consent-gated) | Local | — | backend worker | LiveKit consumer | LiveKit | ≥1 Hz processing | Laptop |
| 14 | Real-Time AI Response Generation | VlmProvider + queue | Local/LAN | — | backend | POST `/questions` | Retrieval | Uncertainty when weak evidence | Laptop/LAN |
| 15 | Speech-to-Text Conversion | faster-whisper | Local | MIT | mobile and/or backend | STT endpoint / on-device | Mic audio | WER EN/AR | Laptop |
| 16 | Text-to-Speech Conversion | Piper EN | Local | MIT | backend | `POST /tts` | Answer text | Intelligible audio | Laptop |
| 17 | Arabic Voice Interaction | Piper AR + faster-whisper + PaddleOCR AR + Qwen-VL | Local/LAN | MIT/Qwen — **benchmark before “complete” claim** | mobile + backend | STT+TTS+OCR | AR models tested | Pass/fail matrix published | Laptop/LAN |
| 18 | Real-Time Audio Processing | WebRTC audio | Local | WebRTC | mobile | LiveKit publish | LiveKit | Audio on dashboard | Phone + LAN |
| 19 | Voice Commands | STT + intents | Local | — | mobile + backend | Flutter + API | STT | Command works | Phone |
| 20 | Live Camera Streaming | LiveKit WebRTC | Self-hosted | Apache-2.0 | mobile | `livekit_client` | Token API | Video on dashboard | Phone |
| 21 | Real-Time Video Processing | Frame worker | Local | — | backend | Consumer → vision | Pipeline | DB updates | Laptop |
| 22 | Real-Time Notifications and Updates | LiveKit data | Self-hosted | Apache-2.0 | mobile + dashboard | `publishData` | Data token grant | Alert < 1s | LAN |
| 23 | Cloud and Local Server Communication | FastAPI + self-hosted LiveKit (same LAN) | LAN | OSS | backend | All APIs | Network | Demo on subnet | LAN |
| 24 | Remote Device Connectivity | LiveKit + HTTP + optional TURN/VPN | Cross-network | OSS software; infra effort | clients + backend | Token + REST | **Not MVP** without team-approved TURN/VPN | Document limitations | Variable |
| 25 | Two-way mobile-to-desktop communication | A/V + data + REST | LAN | OSS | mobile | Publisher role | Questions API | Dashboard sees Q | — |
| 26 | Two-way desktop-to-mobile communication | Data/RPC (`operator`: data yes, A/V no) | LAN | OSS | dashboard + backend | `operator` token | Task 28 verification | Phone receives msg | — |
| 27 | Mobile Application Development | Flutter | Local build | BSD | mobile | `frontend/mobile` | APIs | A11y shell | Dev machine |
| 28 | Web Dashboard | React + Vite | Local | MIT | dashboard | `frontend/dashboard` | APIs+LiveKit | Dashboard loads | Laptop |
| 29 | Live Monitoring | LiveKit + frames API | LAN | OSS | dashboard | Viewer UI | Frames API | Live metadata | Laptop |
| 30 | Backend API Integration | FastAPI | Local | MIT | backend | `/api/v1/*` | Session token auth | 43+ tests | Laptop |
| 31 | Database Management | PostgreSQL | Local | PostgreSQL | database | migrations | — | Schema applies | Laptop |
| 32 | User Permissions Management | Consent UI + session API tokens + LiveKit JWT | Local | OSS | clients + backend | Token roles | LiveKit | `session_id` alone → 401; operator data-only | — |
| 33 | Data Storage and Retrieval | PostgreSQL + SessionStore | Local | OSS | database + backend | Store impl | Consent before persist | Session isolated + delete | Laptop |
| 34 | Background Task Scheduling | APScheduler | Local | MIT | backend | worker | Ingest | Jobs run | Laptop |
| 35 | Local AI Model Execution | All models above | Local/LAN | OSS | workers + backend | See model doc | Hardware plan | No paid APIs; task 64 metrics | Laptop/LAN |

---

## Notes

- **ElevenLabs:** reference only — not required.
- **STAR:** optional advanced tasks 71–74 in `development-implementation-plan.md`.
- **Canonical task list:** `development-implementation-plan.md`.
- **Internal frame ingest:** authenticated (not optional); see task **26**.
- **Production VLM:** insufficient evidence → explicit `uncertainty`; no mock-template answers.

---

## Changelog

| Version | Date | Note |
|---------|------|------|
| 0.1.0 | 2026-11-09 | Initial matrix |
| 0.2.0 | 2026-11-09 | Removed member ownership column; layer-based |
| 0.3.0 | 2026-11-09 | Official capability names; auth, LAN/remote, YOLO, Arabic, operator grants |
