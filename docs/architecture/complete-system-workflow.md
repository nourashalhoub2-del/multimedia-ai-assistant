# Complete System Workflow — Multimedia AI Assistant

| Status | Planning only |
|--------|----------------|
| Cost | $0 — self-hosted |

---

## 1. End-to-end flow (22 steps mapped)

| Step | Activity | Technology | Layer | Output |
|------|----------|------------|-------|--------|
| 0 | **Consent + recording indicator** | Flutter UI + policy doc | mobile | Consent flag **before** persist/stream |
| 1 | User opens app | Flutter | mobile | App shell |
| 2 | Grants camera/mic | OS permissions + in-app consent | mobile | Permission + consent state |
| 3 | Obtain session API token | `Authorization: Bearer` (not `session_id` alone) | mobile + backend | Session-bound credential |
| 4 | Connect LiveKit | `livekit_client`, self-hosted **LAN** URL | mobile | Connected room |
| 5 | Publish A/V | WebRTC (RTP/RTCP) | mobile | Video + audio tracks |
| 6 | Dashboard joins | `livekit-client` JS, `operator` or `viewer` token | dashboard | Subscribed tracks; operator data-only |
| 7 | Dashboard monitoring | UI + REST history/frames (authorized) | dashboard | Live panel |
| 8 | Frame sampling | LiveKit **egress** or **server consumer** → bytes | backend → vision-worker | JPEG/PNG buffer |
| 9 | Quality + dedup | OpenCV (blur, hash, hist) | vision-worker | accept/reject |
| 10 | Object detection | YOLOv8n / YOLOX (license documented) | vision-worker | `detections[]` |
| 11 | OCR EN + AR | PaddleOCR | vision-worker | `ocr_lines[]` |
| 12 | Embeddings | OpenCLIP / CLIP | vision-worker | vector + `clip_embedding_id` |
| 13 | Persist | PostgreSQL + pgvector (consent-gated) | database | `frame_id`, metadata |
| 14 | STT question | faster-whisper (local) or Flutter on-device | mobile/backend | `question_text` |
| 15 | NLP / intent | Rule router | backend | retrieval query |
| 16 | Evidence retrieval | pgvector + time window | backend + database | ranked `FrameEvidence` |
| 17 | VLM analysis | Local SmolVLM or LAN Ollama Qwen-VL | backend | `VlmAnswerDraft`; **uncertainty** if weak |
| 18 | Grounded answer | `QuestionService` | backend | `QuestionResponse` — no mock templates in production |
| 19 | TTS | Piper (en/ar when certified) | backend | WAV/OGG stream |
| 20 | Audio to phone | HTTP download or LiveKit data + local play | mobile | Spoken answer |
| 21 | Dashboard UI | Frames, OCR, Q&A, evidence_refs | dashboard | Operator view |
| 22 | Bidirectional msgs | LiveKit `publishData` / RPC (`operator`) | dashboard + mobile | Commands, notifications |
| 23 | Historical Q | `GET /history` + vector search | backend | Past evidence |

---

## 2. Semantic search and similarity (steps 15–16 detail)

**Image Similarity Detection (6), Vector-Based Search (11), AI-Powered Image Analysis (12):**

- CLIP/OpenCLIP embedding per accepted frame → store in pgvector.
- **Duplicate/near-duplicate:** cosine similarity vs recent N frames (vision-worker dedup gate).
- **“Have I seen this before?”** — compare query embedding of current ROI or full frame to history (threshold + session scope).

**Semantic Image Search (10), evidence retrieval, historical Q:**

- Text query → CLIP text encoder **or** use OCR/detection keywords as first-stage filter.
- pgvector: `ORDER BY embedding <=> query_vector LIMIT k` within `session_id`.
- Merge with recency (last 30–120 s) for “what did the camera recently see?”
- Pass top-k `FrameEvidence` to VLM with **one** low-res image max (RAM policy).

**Together:** retrieval = **structured** (OCR labels, YOLO classes, time) + **vector** (CLIP) → `list_recent_frame_evidence` / future `retrieve_evidence(session, query)`.

---

## 3. Timing diagram (conceptual)

```
Mobile publish video ─────────────────────────────────────────────►
Frame worker (1–3 Hz)     ▼sample   ▼sample   ▼sample
M2 pipeline               [opencv→yolo→ocr→clip→db]
User speaks question ─────────────●
STT (Whisper)                     [====]
POST /questions ───────────────────────●──────► VLM (queued) ──► Piper TTS ──► play
Dashboard data message ◄────────────────────────────────── RPC/data ─────────────►
```

Heavy stages are **serialized** on 8 GB hardware.

---

## 4. LiveKit session lifecycle

1. Mobile creates or loads `session_id` (UUID v4) and holds **session API token** (task **1**, **67**).
2. Consent + recording indicator active (task **15**).
3. `POST /api/v1/livekit/token` role `publisher` (authorized).
4. Dashboard `POST .../token` role `viewer` or **`operator`** (data publish, no A/V — task **28**).
5. Both join `assist-{session_id}` on **self-hosted LiveKit on same LAN** (capability **23**).
6. On disconnect: SDK reconnect on LAN; HTTP Q&A if frames exist.
7. Session end: stop publish; retention/delete per task **66**.

**Remote Device Connectivity (24):** phone on cellular and laptop at home **≠** LAN MVP — requires documented TURN/VPN (task **53**); not assumed free-tier automatic.

**WebRTC note:** RTP carries A/V; RTCP provides feedback — **no custom stack**.

---

## 5. Desktop → mobile without camera publish

**Current code** (`backend/app/services/livekit/token.py`):

- `publisher`: `can_publish=True`, `can_publish_data=True`
- `viewer`: `can_publish=False`, `can_publish_data=False` ← **blocks dashboard data**

**Proposed contract (team approval):**

| Role | Video/audio publish | Data/RPC publish | Subscribe |
|------|--------------------|------------------|-----------|
| `publisher` | yes | yes | yes |
| `operator` | no | **yes** | yes |
| `viewer` | no | no (read-only) | yes |

Or set `can_publish_data=True` for `viewer` while `can_publish=False` (LiveKit supports data without media publish when grants allow).

---

## 6. NLP scope (step 14)

**MVP (free):** keyword/intent rules (`sign`, `left`, `what changed`) + STAR optional subgraph (WOW doc).

**Not required for $0 MVP:** large cloud LLM for intent — question text goes to retrieval + VLM with evidence bundle.

---

## 7. Background scheduling

| Job | Scheduler | Layer |
|-----|-----------|-------|
| Frame ingest queue | asyncio worker or RQ/APScheduler | backend |
| Retention purge | APScheduler | backend/database |
| Embedding index maintenance | migration scripts | database |
| Health metrics | Optional cron | backend |

---

## 8. Preservation of existing API flow

Existing path remains valid for integration tests:

`POST /questions` → `list_recent_frame_evidence` → `MockVlmProvider` → `MemoryStore`.

Production path swaps store + VLM + adds TTS side channel.

---

## 9. Changelog

| Version | Date |
|---------|------|
| 0.1.0 | 2026-11-09 |
| 0.3.0 | 2026-11-09 | Consent/auth/LAN-remote; layer labels; official capability refs |
