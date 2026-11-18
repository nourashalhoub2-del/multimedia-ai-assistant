# Qwen3-VL-2B-Instruct local setup (optional second VLM)

**Optional and OFF by default.** SmolVLM-256M (`VLM_PROVIDER=local_smol`, see
`docs/smolvlm-model-setup.md`) stays the default image VLM. Qwen3-VL is only used
when `VLM_PROVIDER=local_qwen` is set. Nothing downloads automatically. Keep the
weights outside git: `backend/.models/` is ignored (AGENTS rule 7).

## Model

| Item | Value |
|---|---|
| Hugging Face id | `Qwen/Qwen3-VL-2B-Instruct` |
| Pinned revision | `89644892e4d85e24eaac8bacfd4f463576704203` |
| `model.safetensors` | 4,255,140,312 bytes, SHA-256 `7de1838c87a5349b016c26a1c3f7d2bc400a3d485f95ef39a7059ffd734977a0` (the file's LFS oid on Hugging Face) |
| License | Apache-2.0 (`cardData.license` of the repository) |
| Architecture | `Qwen3VLForConditionalGeneration` (BF16 checkpoint) |
| Runtime | `transformers` ≥ 4.57 and CPU `torch`; weights are loaded as **float32** on CPU |
| RAM | Measured in `docs/results/qwen3-vl-2b-vs-smolvlm-2026-11-18.md`. Expect several GB: 2B parameters × 4 bytes |

Files of the pinned revision:
- `chat_template.json`, `config.json`, `generation_config.json`, `merges.txt`
- `model.safetensors`
- `preprocessor_config.json`, `tokenizer.json`, `tokenizer_config.json`
- `video_preprocessor_config.json`, `vocab.json`

Check the weights after downloading:

```powershell
(Get-FileHash .\model.safetensors -Algorithm SHA256).Hash   # must equal the SHA-256 above
```

## Environment

```ini
VLM_PROVIDER=local_qwen
QWEN_VL_MODEL_PATH=C:\path\to\qwen3-vl-2b-instruct
QWEN_VL_MAX_NEW_TOKENS=64
VLM_TIMEOUT_SECONDS=60
```

## Behaviour

- **Same rules as SmolVLM.** `QwenVlProvider` subclasses `SmolVlmProvider` and changes only model loading and generation. It uses the same evidence gate, answer verification, sentence formatting, safety refusals, prompt and abstention policy.
- **Shared inference lock.** Loading and generation run inside the process-wide `heavy_inference` lock, the same one detection, OCR, embedding, SmolVLM and Whisper use.
- **Image size on CPU.** Images are capped at 512 × 512 px, about 256 visual tokens. The checkpoint default allows up to 16.7 MP.
- **Failing safely.** These all give an explicit high-uncertainty answer instead of a model answer:
  - missing or invalid weights → `vlm_unavailable`;
  - running out of memory while loading or generating → `vlm_unavailable`;
  - a generation timeout → `inference_timeout`.

  It never silently switches to SmolVLM.

## Verification

```powershell
$env:VIEWSENSE_REAL_QWEN_VL='1'
$env:QWEN_VL_MODEL_PATH='C:\path\to\qwen3-vl-2b-instruct'
$env:HF_HUB_OFFLINE='1'
cd backend
.venv\Scripts\python.exe -m pytest -q tests/integration/test_qwen_vl_real.py
```

Comparison with SmolVLM on the same 86 questions: `backend/benchmarks/compare_vlms.py`.
