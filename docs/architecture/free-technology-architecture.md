# Free Technology Architecture — Multimedia AI Assistant

| Field | Value |
|-------|--------|
| **Status** | Planning document — not approved for implementation |
| **Cost policy** | **$0** — no paid inference APIs, subscriptions, or proprietary cloud AI |
| **Repository baseline** | `develop` @ merge `8a9ad6b` (core backend merged) |
| **Task list** | `development-implementation-plan.md` (unified, Week 1–4) |
| **Related** | `docs/api-contract.md`, `docs/vlm-adapter-design.md`, `AGENTS.md` |

---

## 1. Purpose

Redesign the system around **open weights**, **self-hosted** services, and **local inference** while **preserving** existing FastAPI contracts, `VlmProvider`, `SessionStore`, evidence schemas, and LiveKit token service.

---

## 2. Repository inspection summary (verified)

| Area | State |
|------|--------|
| **Backend (M3)** | Implemented: health, questions, frames, history, LiveKit token; `MemoryStore`; `MockVlmProvider`; 43 tests |
| **Mobile** | Not implemented on `develop`; sprint planned Expo — **migration target: Flutter** |
| **Dashboard** | Not implemented; placeholder paths only on remote branches |
| **M2 vision/DB** | Not implemented on `develop`; assigned in sprint (OpenCV, YOLO, PaddleOCR, CLIP, PostgreSQL) |
| **STAR scene graph** | Described in `docs/project-planning/` WOW proposal only — **not in application code** |

---

## 3. Architecture conflicts with prior assumptions

| Topic | Existing state | Free-stack resolution |
|-------|----------------|----------------------|
| Hosted HF Inference | Mentioned in sprint model plan | **Remove from critical path**; local/network Ollama/llama.cpp only |
| ElevenLabs TTS | Discussed in migration assessment | **Optional reference only**; **Piper** is required TTS |
| Expo mobile | `AGENTS.md` | **Flutter** (team approval — doc-only here) |
| LiveKit Cloud | Contract examples use cloud URL | **Self-hosted LiveKit server** (OSS) on LAN |
| Viewer token | `can_publish_data` only for `publisher` | Role **`operator`**: `can_publish_data=True`, `can_publish=False` — verify in task **28** |
| API authorization | `session_id` in body/query only | **Session-bound API token** required; `session_id` alone must not authorize (tasks **1**, **67**) |
| Frame ingest | — | **`POST /frames/process` mandatory auth** (task **26**) |
| `MemoryStore` | In-memory only | **PostgreSQL + pgvector** (M2) behind same `SessionStore` protocol |
| API contract header | Says only health implemented | Update status in workshop; routes exist on `develop` |

---

## 4. Target logical architecture (all free software)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        LAN / self-hosted ($0)                            │
├──────────────┬──────────────┬───────────────────────────────────────────┤
│ Flutter app  │ Vite dashboard│  LiveKit Server (OSS)                   │
│ publisher    │ viewer+data   │  WebRTC media + data/RPC                │
└──────┬───────┴──────┬────────┴───────────────┬─────────────────────────┘
       │ HTTP/WS      │ HTTP                   │ ingest/subscribe
       ▼              ▼                        ▼
┌──────────────────────────────────────────────────────────────────────────┐
│ FastAPI (M3) — orchestration, JWT for LiveKit, questions, TTS/STT proxy   │
│  • QuestionService + VlmProvider (mock | local | lan-ollama)               │
│  • Optional: STT/TTS worker endpoints (Whisper, Piper)                   │
│  • LiveKit token + (future) egress/frame consumer                          │
│  • STAR query router (future bonus)                                        │
└──────┬───────────────────────────────┬─────────────────────────────────────┘
       │ calls                          │ evidence JSON
       ▼                                  ▼
┌──────────────────────┐    ┌────────────────────────────────────────────┐
│ Vision worker (M2)   │    │ PostgreSQL + pgvector (M2)                  │
│ OpenCV, YOLO,        │    │ frames, OCR, detections, embeddings, history│
│ PaddleOCR, CLIP      │    └────────────────────────────────────────────┘
└──────────────────────┘
       ▲
       │ sampled frames
┌──────┴───────┐
│ Stronger PC  │  optional: Ollama Qwen-VL / larger VLMs (LAN only)
│ (no cloud)   │
└──────────────┘
```

---

## 5. Technology stack (mandated, all evaluable as free/OSS)

| Layer | Technology | License / cost |
|-------|------------|----------------|
| Mobile | Flutter | BSD-style |
| Dashboard | React + Vite + TypeScript | MIT |
| Backend | Python + FastAPI | MIT / BSD |
| DB | PostgreSQL + pgvector extension | PostgreSQL License / OSS |
| Realtime | LiveKit server + WebRTC (RTP/RTCP inside WebRTC) | Apache-2.0 (server) |
| Vision prep | OpenCV | Apache-2.0 |
| Detection | YOLO / YOLOX (Ultralytics or Megvii per choice) | AGPL / Apache — **team picks weights** |
| OCR | PaddleOCR + Arabic models | Apache-2.0 |
| Embeddings | CLIP / OpenCLIP | MIT / Apache |
| VLM | SmolVLM, Moondream, Qwen-VL family (local) | Per model card |
| STT | Whisper / faster-whisper | MIT |
| TTS | Piper | MIT |
| Scheduler | APScheduler (or asyncio + worker queue) | MIT |
| Auth | LiveKit JWT + **required** session API tokens; internal ingest key/mTLS | — |

**ElevenLabs:** reference/comparison only — **not in architecture critical path.**

---

## 6. Preserve existing M3 interfaces

| Artifact | Action |
|----------|--------|
| `VlmProvider` + `MockVlmProvider` | Keep; add `LocalSmolVlmProvider`, `LanOllamaVlmProvider` |
| `SessionStore` / `MemoryStore` | Keep; add `PostgresSessionStore` implementing same protocol |
| `FrameEvidence`, `QuestionCreate`, LiveKit schemas | Keep; **additive** fields only via contract version |
| `POST /api/v1/questions` | Keep; extend response optional `audio_url` / `tts_format` later |
| LiveKit token endpoint | Keep; **extend grants** for dashboard data publish |

---

## 7. Execution topology

| Node | Role | Always-on workloads | On-demand workloads |
|------|------|---------------------|---------------------|
| **Laptop (i7, 8 GB)** | Dev API + dashboard + DB | FastAPI, PostgreSQL, Piper small, faster-whisper tiny/base | Sequential VLM (SmolVLM-256M quant) |
| **Same LAN PC (≥16 GB / GPU)** | Inference peer | Ollama: Qwen2.5-VL-3B or Qwen3-VL-2B | Moondream 2B, larger Qwen3-VL |
| **Mobile** | Capture + play audio | Camera/mic publish, STT optional on-device | — |

**Rule:** Never run YOLO + PaddleOCR + VLM + Whisper **simultaneously** on 8 GB — **queue** heavy jobs.

---

## 8. Security and privacy (architecture-level)

- **Consent + recording indicator** before camera/mic publish, frame sampling, or DB persistence (task **15** blocks **24, 27, 29**).
- Self-hosted LiveKit on **same LAN** for MVP (**Cloud and Local Server Communication (23)**); **Remote Device Connectivity (24)** needs team-approved TURN/VPN (task **53**) — not default $0 across arbitrary networks.
- API secrets in `.env` only; Flutter holds **no** third-party AI keys.
- Session-bound rooms `assist-{session_id}`; LiveKit JWT TTL from existing config; **API routes reject mismatched session token**.
- Production VLM: **explicit uncertainty** when evidence insufficient — no mock-template answers (tasks **48**, **65**).
- YOLOv8n **AGPL-3.0** vs YOLOX **Apache-2.0** — team license decision before shipping weights (task **19**).
- Arabic **Voice Interaction (17)** gated on OCR/STT/TTS benchmarks (tasks **21**, **33**, **34**, **47**).
- No face recognition pipeline; no navigation safety claims in copy layer.
- Retention/deletion: TTL + `DELETE session` (tasks **66**).

---

## 9. What this document does not do

- Does not change `docs/project-planning/` sprint Word plan.
- Does not modify application source code.
- Does not select a single YOLO checkpoint (see `ai-model-comparison.md`).

---

## 10. Changelog

| Version | Date | Note |
|---------|------|------|
| 0.1.0 | 2026-11-09 | Initial free-stack architecture |
| 0.3.0 | 2026-11-09 | Privacy gate, API auth, LAN/remote, operator, VLM/YOLO/Arabic policies |
