# Hardware and Performance Assessment

**Machine:** Intel Core i7-10510U, 8 GB RAM, Intel UHD, no dGPU.  
**Policy:** $0 cloud; optional stronger **existing LAN PC**.

---

## 1. RAM budget (8 GB laptop)

| Component | Resident RAM (typical) | Can coexist? |
|-----------|------------------------|--------------|
| Windows + OS | ~3–4 GB | baseline |
| PostgreSQL | ~200–500 MB | with API |
| FastAPI + uvicorn | ~100–200 MB | yes |
| LiveKit **client** tests | varies | dev only |
| YOLOv8n ONNX/PT | ~200 MB + inference peak | **serialize** |
| PaddleOCR | ~500 MB–1.5 GB | **serialize** |
| OpenCLIP ViT-B-32 | ~500 MB | **serialize** |
| faster-whisper base | ~1–1.5 GB | **on question only** |
| SmolVLM-256M int4 | ~1–2 GB | **on question only** |
| Piper | ~50–200 MB | after VLM |

**Conclusion:** **Only one heavy model at a time**; frame pipeline and VLM must not overlap peaks.

---

## 2. CPU inference feasibility

| Workload | Expected behavior on i7-10510U | Real-time claim |
|----------|------------------------------|-----------------|
| YOLOv8n @ 640p | ~2–8 FPS batch 1 | **Sub-real-time OK** for 1–3 Hz sampling |
| PaddleOCR | ~0.5–3 s / frame | Not per-frame at 30 FPS — **sample** |
| CLIP embed | ~0.2–1 s / frame | OK at low rate |
| SmolVLM-256M | ~5–30 s / question | **Not real-time** — honest UX (“thinking”) |
| Whisper base | ~RT to 2× audio length | Acceptable for questions |
| Piper | faster than real time | OK |

**Do not promise** full 30 FPS AI pipeline on this laptop.

---

## 3. Model storage (disk)

| Bundle | Approx size |
|--------|-------------|
| Minimal demo | 5–10 GB |
| Full evaluation (all VLMs downloaded) | 30–80 GB |

Use **external disk or LAN PC** for full model zoo.

---

## 4. What runs where

| Component | Laptop (8 GB) | Strong LAN PC (≥16 GB or GPU) |
|-----------|---------------|-------------------------------|
| FastAPI + PostgreSQL | **Yes** | Optional replica |
| LiveKit server | **Yes** (small rooms) | Preferred if many peers |
| YOLO + OCR + CLIP worker | **Yes** (throttled) | Optional offload |
| SmolVLM-256M | **Yes** (primary VLM) | — |
| Moondream 0.5B | **Yes** (secondary) | — |
| Moondream 2B | No | **Yes** |
| Qwen2.5-VL-3B / Qwen3-VL-2B | No | **Yes** (Ollama) |
| Qwen3-VL-4B / 8B | No | **Yes** if VRAM/RAM sufficient |

---

## 5. Simultaneous vs sequential

**Sequential pipeline (required on laptop):**

1. Frame job: OpenCV → YOLO → OCR → CLIP → DB.  
2. Question job: Whisper STT → retrieve → VLM → Piper.

Use **mutex/queue** in M3 worker (document in implementation plan).

---

## 6. Performance mitigations

- Sample frames at **1–3 Hz** after quality gate.
- Cap VLM images to **1–2** low-res frames.
- Use OCR JSON in prompt (less vision compute).
- Pre-warm models on session start (optional).
- Dashboard shows **processing backlog** indicator.

---

## 7. Monitoring (demo / Week 4)

- Log stage timings: detect, ocr, embed, vlm, tts.
- Track RSS memory per worker.
- No claim of “real-time” without measured p95.

---

## 8. Changelog

| Version | Date |
|---------|------|
| 0.1.0 | 2026-11-09 |
