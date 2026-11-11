# Vision Model Setup (object detection + OCR) — requires approval

**Nothing in this guide has been installed or run.** No model files exist in the repository or on the development PC (checked 2026-11-10). Every step that downloads something needs the user's approval first. Never commit model files (AGENTS rule 7). Keep them outside the repository, e.g. `C:\viewsense-models\`.

Already installed (2026-11-10): `Pillow 11.3.0`, `numpy 2.5.4` in `backend/.venv`. They decode images and do the YOLO pre/post-processing.

## 1. Object detection — recommended: YOLO11n (or YOLOv8n) exported to ONNX

| Item | Value |
|---|---|
| Provider | `VISION_DETECTOR=yolo_onnx` (`app/services/vision/onnx_yolo.py`) |
| Runtime | `onnxruntime` (CPU wheel ≈ 12–17 MB). **No PyTorch needed** |
| Model file | `yolo11n.onnx` ≈ 10–11 MB, or `yolov8n.onnx` ≈ 12 MB (80 COCO classes, 640×640 input) |
| Labels | Read from the ONNX `names` metadata that Ultralytics embeds. Otherwise set `VISION_DETECTOR_LABELS_PATH` to a text file with one label per line |
| Output layouts handled | `(1, 84, 8400)` (v8/11) and end-to-end `(1, N, 6)` |
| CPU | Expect tens to a few hundred ms per frame on a laptop CPU (**estimate, not measured**). `VISION_THREADS` bounds CPU use |
| GPU | `VISION_DEVICE=cuda` only with `onnxruntime-gpu` and a matching CUDA install; refused otherwise |
| Licence | **Ultralytics YOLO models and code are AGPL-3.0.** Fine for an open academic project; a closed or commercial deployment needs an Ultralytics licence. A permissive alternative (e.g. an Apache-2.0 detector) would need its own output decoder |

Steps (after approval):

```powershell
# 1. Runtime (small)
backend\.venv\Scripts\python.exe -m pip install "onnxruntime>=1.20,<2"
# 2. Model: obtain yolo11n.onnx from a trusted source, or export it on another machine with:
#    pip install ultralytics; yolo export model=yolo11n.pt format=onnx imgsz=640
#    (ultralytics pulls in PyTorch, roughly 1-2 GB: do NOT install it in the backend venv)
#    Record the file's SHA-256 next to it.
# 3. Configure (.env, never committed)
VISION_DETECTOR=yolo_onnx
VISION_DETECTOR_MODEL_PATH=C:\viewsense-models\yolo11n.onnx
# 4. Verify
$env:VIEWSENSE_REAL_YOLO_ONNX="C:\viewsense-models\yolo11n.onnx"
backend\.venv\Scripts\python.exe -m pytest -q -s backend\tests\integration\test_vision_models_real.py
```

For a real-scene check, also set `VIEWSENSE_REAL_SCENE_IMAGE` to a **non-private, consented** photo kept outside the repository, and `VIEWSENSE_REAL_SCENE_EXPECT_LABEL` (e.g. `person`).

## 2. OCR — PaddleOCR (English; Arabic needs evaluation)

| Item | Value |
|---|---|
| Provider | `VISION_OCR=paddleocr` (`app/services/vision/adapters.py`, 2.x and 3.x result formats) |
| Runtime | `paddleocr` + `paddlepaddle` (CPU). The paddlepaddle wheel is **large (≈ 100–200 MB)**: needs explicit approval |
| Models | Detection + recognition model directories (mobile variants ≈ 5–20 MB each), set as absolute paths. The adapter never lets PaddleOCR download by name |
| Arabic | `VISION_OCR_LANGUAGE=ar` maps to PaddleOCR's `arabic` recognition models. **Arabic accuracy is unverified.** It needs an evaluation on real signs and a native-speaker review before the app claims Arabic reading |
| RTL | Handled after OCR: lines are grouped into rows, and Arabic rows are ordered right to left (`providers.reading_order`) |
| Licence | Apache-2.0 |
| Lighter alternative | RapidOCR (`rapidocr-onnxruntime`, Apache-2.0) runs PaddleOCR models on onnxruntime. It needs a new adapter (not written) |

Steps (after approval):

```powershell
backend\.venv\Scripts\python.exe -m pip install paddlepaddle paddleocr
# Place the det/rec model directories under C:\viewsense-models\ocr\
VISION_OCR=paddleocr
VISION_OCR_LANGUAGE=en
VISION_OCR_DET_MODEL_DIR=C:\viewsense-models\ocr\det
VISION_OCR_REC_MODEL_DIR=C:\viewsense-models\ocr\rec
$env:VIEWSENSE_REAL_OCR_DET_DIR="C:\viewsense-models\ocr\det"; $env:VIEWSENSE_REAL_OCR_REC_DIR="C:\viewsense-models\ocr\rec"
backend\.venv\Scripts\python.exe -m pytest -q -s backend\tests\integration\test_vision_models_real.py
```

## 3. Image embeddings — OpenCLIP ViT-B-32 (512-d)

| Item | Value |
|---|---|
| Provider | `EMBEDDING_PROVIDER=openclip` (`app/services/vision/embeddings/`) |
| Runtime | **PyTorch CPU** + `open-clip-torch` (installed in `backend/.venv`, 2026-11-11) |
| Architecture | `OPENCLIP_MODEL_ARCH=ViT-B-32` only (512-d; must match `EMBEDDING_DIMENSIONS=512`) |
| Weights | **Not downloaded by the app.** Provide a local checkpoint path via `EMBEDDING_MODEL_PATH` |
| Checkpoint format | Single `.pt`/`.bin` file **or** directory containing `open_clip_pytorch_model.bin` (state dict for ViT-B-32) |
| Recommended file | OpenCLIP ViT-B-32 weights trained on LAION-2B (e.g. OpenAI-compatible `ViT-B-32.pt` export) — **verify license** (`docs/architecture/ai-model-comparison.md`) |
| Disk (estimate) | ViT-B-32 checkpoint ≈ **350–400 MB** (`.pt` / `.bin`; not in repo) |
| RAM (estimate, CPU) | ≈ **1.2–1.8 GB** peak during first `encode_image` on 8 GB laptop (PyTorch 2.15 + model; measure on your machine) |
| Lazy load | Model loads on **first** `embed_rgb` only (`OpenClipEmbeddingProvider._ensure_loaded`); not at app startup when `EMBEDDING_PROVIDER=none` |
| No auto-download | `pretrained=None`; missing path → `EmbeddingUnavailable` / startup validation failure |
| CPU | One embedding per frame; runs **after** detect/OCR in the shared `InferenceExecutor` (sequential) |
| PostgreSQL | Vectors persist to `visual_observations.clip_embedding` (migration 0005) when visual memory records pipeline output |

Steps (checkpoint requires **explicit approval**):

```powershell
# Runtime (open-clip-torch already in .venv if pip install completed)
backend\.venv\Scripts\python.exe -c "import torch, open_clip; print(torch.__version__, open_clip.__version__)"
# Place approved weights outside the repo, e.g. C:\viewsense-models\openclip\ViT-B-32.pt
EMBEDDING_PROVIDER=openclip
EMBEDDING_MODEL_PATH=C:\viewsense-models\openclip\ViT-B-32.pt
EMBEDDING_DEVICE=cpu
OPENCLIP_MODEL_ARCH=ViT-B-32
EMBEDDING_DIMENSIONS=512
$env:VIEWSENSE_REAL_OPENCLIP_CHECKPOINT="C:\viewsense-models\openclip\ViT-B-32.pt"
backend\.venv\Scripts\python.exe -m pytest -q backend\tests\integration\postgresql\test_embedding_persistence.py::test_real_openclip_checkpoint_produces_stored_vector -v
```

Task **22** remains **PARTIAL** until the opt-in test above passes on a real checkpoint (no fabricated vectors in CI).

## 4. Running the backend with real vision (development only)

```powershell
$env:APP_ENV="development"; $env:FRAME_INGESTION_ENABLED="true"; $env:VLM_PROVIDER="grounded"
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
curl http://127.0.0.1:8000/api/v1/capabilities   # object_detection.state should become "ready" after the first frame
```

Use `--host 127.0.0.1` unless the phone must reach it. Startup fails with a clear error if a selected model path is missing. A model that fails to load is reported as `unavailable` (reason `runtime_not_installed` / `load_failed`), and frames then return `status: "unavailable"` with no evidence.
