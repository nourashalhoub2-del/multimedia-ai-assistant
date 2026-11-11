# SmolVLM-256M-Instruct local setup (Task 42)

**Nothing here downloads automatically.** Place approved weights outside the repository (AGENTS rule 7), e.g. `C:\viewsense-models\smolvlm-256m-instruct\`.

## Model

| Item | Value |
|------|-------|
| Hugging Face id (reference) | `HuggingFaceTB/SmolVLM-256M-Instruct` |
| License | Apache-2.0 (verify on model card before use) |
| Runtime | `transformers` ≥ 4.45 + existing **CPU `torch`** in `.venv` |
| Expected disk | ~250–600 MB (quantized variants vary) |
| Expected RAM (CPU) | ~1.5–2.5 GB peak during inference on 8 GB laptop (**estimate**; measure after install) |
| Device | **CPU only** in this integration (`SMOL_VLM` refuses non-cpu) |

## Required directory layout (`SMOL_VLM_MODEL_PATH`)

Point at a folder that looks like a Hugging Face snapshot (offline load uses `local_files_only=True`):

```
smolvlm-256m-instruct/
  config.json
  model.safetensors   # or pytorch_model.bin, or model.safetensors.index.json + shards
  tokenizer.json
  tokenizer_config.json
  preprocessor_config.json
  (optional) processor_config.json, special_tokens_map.json
```

`config.json` must be valid JSON with a `model_type` compatible with SmolVLM / Idefics family.

## Environment

```ini
VLM_PROVIDER=local_smol
SMOL_VLM_MODEL_PATH=C:\viewsense-models\smolvlm-256m-instruct
SMOL_VLM_MAX_NEW_TOKENS=96
VLM_TIMEOUT_SECONDS=60
FRAME_INGESTION_ENABLED=true
```

Ephemeral RGB previews for VLM are captured at frame ingest (not stored in PostgreSQL).

## Optional packages (after approval)

```powershell
backend\.venv\Scripts\python.exe -m pip install "transformers>=4.45,<5"
```

`torch` is already present for OpenCLIP in many dev setups; use the existing CPU wheel.

## Verification (after weights are placed)

```powershell
$env:VIEWSENSE_REAL_SMOL_VLM='1'
$env:SMOL_VLM_MODEL_PATH='C:\viewsense-models\smolvlm-256m-instruct'
backend\.venv\Scripts\python.exe -m pytest -q tests/integration/test_smol_vlm_real.py
```

Task **42** remains **PARTIAL** until that opt-in test passes on your machine.

## RAM measurement (optional, after weights exist)

```powershell
# Windows: observe Working Set in Task Manager while the opt-in test runs.
# Linux: /usr/bin/time -v pytest ...
```

Record peak RSS in `PROJECT_STATUS.md` when measured; do not guess.
