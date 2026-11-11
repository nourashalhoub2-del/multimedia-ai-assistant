# AI Model Comparison — Local / Free Only

**Policy:** No paid hosted inference. Weights downloaded once; inference on **laptop** or **LAN peer**.

**Hardware reference:** Intel i7-10510U, 8 GB RAM, Intel UHD, no NVIDIA GPU.

**Legend:** Primary = demo default; Secondary = fallback; Optional = LAN/GPU machine; Experimental = benchmark only.

### Task 64 benchmark record (required per model)

For **every** VLM row below, when measured, append a row to the benchmark table with: **model version/revision**, **quantization**, **runtime** (transformers / llama.cpp / Ollama), **hardware**, **peak RAM**, **latency p50/p95**, **answer quality rubric** (grounding, hallucination), **license**.

| Model | Version | Quant | Runtime | Hardware | Peak RAM | p50/p95 | Quality notes | License |
|-------|---------|-------|---------|----------|----------|---------|---------------|---------|
| *(fill on measure)* | | | | | | | | |

**Production policy:** insufficient evidence → high `uncertainty` and honest text; **never** mock-template or fabricated scene answers when not using `MockVlmProvider`.

---

## 1. Vision-language models (all evaluated — none removed)

| Model | Params | License (verify HF card) | Disk (approx) | RAM inference (approx) | CPU i7-8GB | AR / EN VQA | Role |
|-------|--------|--------------------------|---------------|-------------------------|------------|-------------|------|
| **SmolVLM-256M-Instruct** | ~0.3B | Apache-2.0 | ~0.5–1 GB | ~1–2 GB quant | **Feasible** slow | EN primary; AR **test** | **Primary (laptop)** |
| **Moondream 0.5B** | 0.5B | Apache-2.0 | ~1 GB int4 | ~1–3 GB | Feasible | EN; AR weak | **Secondary (laptop)** |
| **Moondream 2B** | ~2B | Apache-2.0 | ~2–4 GB quant | ~4–6 GB+ | **Poor alone on 8 GB** | EN | **Optional (LAN PC)** |
| **SmolVLM 2B** | 2B | Apache-2.0 | ~4 GB+ | ~5 GB+ | Poor on 8 GB | Test FR/AR | Optional (LAN) |
| **Qwen2.5-VL-3B** | 3B | Apache-2.0 (Qwen) | ~6–8 GB quant | **>6 GB** | **Not on 8 GB laptop** | Strong multilingual | **Primary (LAN Ollama)** |
| **Qwen3-VL-2B** | 2B | Apache-2.0 | ~4–6 GB quant | ~5–8 GB | Marginal | Strong AR potential | **Secondary (LAN)** |
| **Qwen3-VL-4B** | 4B | Apache-2.0 | ~8 GB+ quant | **>8 GB** | LAN GPU/CPU strong PC | Strong | Optional |
| **Qwen3-VL-8B** | 8B | Apache-2.0 | ~16 GB+ | **>12 GB** | **Strong PC only** | Strong | Experimental |

### VLM selection policy

| Tier | Model | When |
|------|-------|------|
| **Primary (offline / CI)** | `MockVlmProvider` | Tests, no GPU |
| **Primary (laptop demo)** | SmolVLM-256M int4 (llama.cpp/transformers) | Short answers, 1 image + OCR JSON |
| **Primary (quality demo)** | Qwen2.5-VL-3B or Qwen3-VL-2B via **Ollama on LAN** | Arabic/English course demo |
| **Secondary** | Moondream 0.5B | Backup if SmolVLM fails |
| **Optional** | Moondream 2B, SmolVLM 2B, Qwen3-VL-4B | Teammate machine |
| **Experimental** | Qwen3-VL-8B | Research/compare only |

**Arabic Voice Interaction (17):** Do not claim complete support until **PaddleOCR AR**, **faster-whisper AR (WER logged)**, **Piper AR (existence + license + listening test)**, and **Qwen-VL** are benchmarked (tasks **21**, **33**, **34**, **47**, **64**).

---

## 2. Object detection — YOLO / YOLOX

| Family | Example weights | License | Size | CPU | Role |
|--------|-----------------|---------|------|-----|------|
| YOLOv8n (Ultralytics) | `yolov8n.pt` | AGPL-3.0 (Ultralytics) | ~6 MB | **Feasible** 2–10 FPS | **Primary** |
| YOLOv8s | `yolov8s.pt` | AGPL | ~22 MB | Heavier | Optional |
| YOLOX-Nano | Megvii | Apache-2.0 | small | Feasible | **Secondary** alternative |

**Team must confirm** AGPL acceptability for course/distribution — if not, use **YOLOX-Nano Apache-2.0** weights and document checkpoint file names + licenses in repo (task **19**).

---

## 3. OCR — PaddleOCR

| Model | Purpose | Local | AR quality |
|-------|---------|-------|------------|
| PP-OCRv4 en | English signs | Yes | — |
| PP-OCRv4 / arabic models | Arabic text | Yes | **Benchmark required** |
| Multilingual det + rec | Mixed scenes | Yes | M2 configures |

**Integration:** Vision worker → backend consumes `FrameEvidence.ocr_lines`; Arabic accuracy threshold before capability **17** claims.

---

## 4. CLIP / OpenCLIP

| Model | Dim | Size | Role |
|-------|-----|------|------|
| `ViT-B-32` OpenCLIP | 512 | ~350 MB | **Primary** embeddings |
| ViT-L | 768 | larger | Optional on LAN |

---

## 5. Speech-to-text

| Engine | Model | RAM | AR | Real-time |
|--------|-------|-----|-----|-----------|
| **faster-whisper** | `tiny` | ~1 GB | weak | near RT |
| faster-whisper | `base` | ~1.5 GB | better | OK |
| faster-whisper | `small` | ~2 GB | good | borderline on 8 GB |
| OpenAI Whisper (reference) | same checkpoints | higher RAM | good | slower than faster-whisper |

**Primary:** `faster-whisper` `base` or `small` on laptop **or** mobile on-device STT for questions only.

---

## 6. Text-to-speech — Piper

| Voice | Language | License | Notes |
|-------|----------|---------|-------|
| Piper EN (e.g. `en_US-lessac-medium`) | English | MIT | Primary |
| Piper AR (available community voices) | Arabic | MIT | **Verify voice exists** before promising |
| ElevenLabs | — | Paid API | **Reference only — not required** |

**Primary:** Piper on backend; return `audio/wav` or file URL; Arabic voices **verified** before demo claims.

---

## 7. Simultaneous vs sequential (8 GB laptop)

**Do not run together:** YOLO + PaddleOCR + CLIP + VLM + Whisper.

**Pipeline order per sampled frame:** OpenCV → YOLO → OCR → CLIP → DB write (single worker).

**On question:** Stop or throttle frame worker → Whisper STT → retrieve → **one VLM** → Piper.

---

## 8. Storage requirements (ballpark)

| Component | Disk |
|-----------|------|
| All VLMs (if all downloaded for lab) | 30–80 GB |
| Minimal demo set (YOLOn + OCR + SmolVLM + whisper-base + piper) | ~5–10 GB |
| PostgreSQL data | grows with sessions |

---

## 9. Changelog

| Version | Date |
|---------|------|
| 0.1.0 | 2026-11-09 |
| 0.3.0 | 2026-11-09 | Task 64 benchmark template; Arabic/YOLO/production VLM policy |
