# OpenCLIP ViT-B-32 checkpoint — approval packet (Task 22)

**Status:** Pending your approval. No checkpoint is downloaded by the application.

## Recommended checkpoint

| Field | Value |
|-------|--------|
| Model name | OpenCLIP **ViT-B-32** (OpenAI-pretrained weights, LAION pipeline) |
| Architecture | `ViT-B-32` (`OPENCLIP_MODEL_ARCH=ViT-B-32`, `EMBEDDING_DIMENSIONS=512`) |
| Typical file | `open_clip_pytorch_model.bin` or a single `.pt` state dict |
| Source (verify before download) | [OpenCLIP model zoo](https://github.com/mlfoundations/open_clip/blob/main/docs/openclip_results.md) — pick the ViT-B-32 row and download only from the linked official asset |
| License | **MIT** (OpenCLIP code); pretrained weights follow the dataset/model card on the chosen release — confirm before use |
| Approx. download size | **350–400 MB** (verify on disk after download) |
| Estimated RAM (8 GB laptop, CPU) | **~1.2–1.8 GB** peak on first `encode_image` (measure locally) |
| CPU | Supported via `EMBEDDING_DEVICE=cpu` and existing PyTorch 2.15+cpu wheel |

## Configuration (after approval)

Place weights **outside the repo**, e.g. `C:\viewsense-models\openclip\open_clip_pytorch_model.bin`.

```env
EMBEDDING_PROVIDER=openclip
EMBEDDING_MODEL_PATH=C:\viewsense-models\openclip\open_clip_pytorch_model.bin
EMBEDDING_DEVICE=cpu
OPENCLIP_MODEL_ARCH=ViT-B-32
EMBEDDING_DIMENSIONS=512
```

## Verification command

```powershell
$env:VIEWSENSE_REAL_OPENCLIP_CHECKPOINT="C:\viewsense-models\openclip\open_clip_pytorch_model.bin"
$env:TEST_DATABASE_URL="postgresql://viewsense:viewsense_dev_only@127.0.0.1:5433/viewsense_test"
backend\.venv\Scripts\python.exe -m pytest backend\tests\integration\postgresql\test_embedding_persistence.py::test_real_openclip_checkpoint_produces_stored_vector -v
```

Task **22** remains **PARTIAL** until this opt-in test passes.
