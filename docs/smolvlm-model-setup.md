# SmolVLM-256M-Instruct local setup (Task 42)

**Nothing here downloads automatically.** Place approved weights outside the repository (AGENTS rule 7), e.g. `C:\viewsense-models\smolvlm-256m-instruct\`.

## Model

| Item | Value |
|------|-------|
| Hugging Face id (reference) | `HuggingFaceTB/SmolVLM-256M-Instruct` |
| Pinned revision (verified 2026-11-18) | `d039ab0d4b9311b617e8ffec1d06c8464364aeb3` |
| `model.safetensors` | 513,028,808 bytes, SHA-256 `74dea5904032e5ae99a2e0eef5179e6ac0f1dedc3ab0c7c2a5d4d387c843203e` (the file's LFS oid on Hugging Face) |
| License | Apache-2.0 (`license:apache-2.0` in the Hugging Face metadata of that revision) |
| Runtime | `transformers` ≥ 4.46 (verified with 4.57.6) + **CPU `torch`** (verified with 2.15.0+cpu) |
| Disk | 513 MB weights (BF16 checkpoint, unquantized) + ~5 MB tokenizer/config files |
| RAM (CPU, measured) | See `docs/results/real-vlm-baseline-2026-11-18.md` (peak RSS of the whole benchmark process) |
| Device | **CPU only** in this integration (`SMOL_VLM` refuses non-cpu); weights are loaded as float32 |

The 12 files of the pinned revision are `added_tokens.json`, `chat_template.json`,
`config.json`, `generation_config.json`, `merges.txt`, `model.safetensors`,
`preprocessor_config.json`, `processor_config.json`, `special_tokens_map.json`,
`tokenizer.json`, `tokenizer_config.json` and `vocab.json`. Do not download the
`onnx/` folder; it is not used. Check the weights after downloading:

```powershell
(Get-FileHash .\model.safetensors -Algorithm SHA256).Hash   # must equal the SHA-256 above
```

## CPU behaviour

- Image splitting is **off** (`image_splitting=False` in `smol_vlm_runtime.py`):
  one 512 px view, 64 image tokens. The checkpoint default splits each frame
  into up to 16 tiles (~870 prompt tokens); on the i7-1255U that took 32.7 s
  per answer instead of 3.1 s. Fine print is read by OCR, not by the VLM.
- Generation has a cooperative `VLM_TIMEOUT_SECONDS` deadline; timeout or
  load/runtime failure returns grounded evidence templates with high uncertainty
  and a diagnostic reason code. English answers disclose the limited fallback.
  Loading and waiting for the inference gate can add time outside generation.
- The model answers only from clear current evidence and every answer is
  verified (`smol_vlm_grounding.py`): no safety or navigation wording, no
  identity claims, only detected objects and OCR-read text. Anything else is
  answered by the evidence templates with explicit uncertainty.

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
VLM_TIMEOUT_SECONDS=30
FRAME_INGESTION_ENABLED=true
```

Ephemeral RGB previews for VLM are captured at frame ingest (not stored in PostgreSQL).

Phase 8C adds a separate, default-off historical JPEG path using only existing
consented anonymized PostgreSQL images. See [scope, safeguards, measured limits
and restart instructions](phase8c-historical-smolvlm.md). The stable launcher
remains grounded; historical generation requires `SMOL_VLM_HISTORICAL_SCENES_ENABLED=true`.

The separate local demo launcher `C:\viewsense-models\backend-demo312\start-viewsense-smolvlm.cmd`
was created and real offline inference validated on 2026-11-25. See
[measured answers, limitations and rollback](results/smolvlm-activation-2026-11-25.md).

## Optional packages (after approval)

```powershell
backend\.venv\Scripts\python.exe -m pip install "transformers>=4.46,<5" accelerate
```

`torch` is already present for OpenCLIP in many dev setups; use the existing CPU wheel.
The 2026-11-18 run kept transformers in a separate, git-ignored `backend\.vlm-venv`
and put its `site-packages` on `PYTHONPATH` for `backend\.venv`, so the
main venv stayed unchanged.

## Verification (after weights are placed)

```powershell
$env:VIEWSENSE_REAL_SMOL_VLM='1'
$env:SMOL_VLM_MODEL_PATH='C:\viewsense-models\smolvlm-256m-instruct'
$env:HF_HUB_OFFLINE='1'
cd backend
.venv\Scripts\python.exe -m pytest -q tests/integration/test_smol_vlm_real.py
```

The opt-in tests ask about real fixture images and require a model answer that
cites the OCR evidence, plus a safety refusal. They passed on 2026-11-18 (3 passed).

## Answer benchmark and RAM

```powershell
$env:VLM_PROVIDER='local_smol'
cd backend
.venv\Scripts\python.exe -m benchmarks.run --providers real --stages vlm --dataset fixtures/real
```

It writes `docs/results/real-vlm-baseline-<date>.md/.json`, with accuracy on the
20-item golden set and the 30-image real-vision set, p50/p95 latency, model load
time and peak RSS. Without weights it reports `NOT RUN: <reason>`. The real-vision
evidence (`benchmarks/data/real_vision_evidence.json`) is regenerated in the vision
environment with `python -m benchmarks.vision_evidence --dataset fixtures/real --out benchmarks/data/real_vision_evidence.json`.

## Complete Phase 8 experimental checkpoint (2026-11-29)

Branch: `feature/generative-vlm-integration`. This checkpoint preserves the
experiments, not a validated generative product. The stable grounded launcher
`scripts/start-viewsense-postgres.cmd` remains the recommended default. The
separate `scripts/start-viewsense-generative-demo.cmd` is optional and experimental.

Preserved capabilities include actual offline SmolVLM inference, authorized
retained anonymized JPEG integration, scoped four-thread execution with restoration,
scene-intent routing, exact image/evidence association, contextual claim verification,
partial verified enrichment, grounded fallback preservation, and model-readiness
and answer-source diagnostics. Existing safeguards and inference bounds remain.

Measured results must be distinguished:

- Controlled Phase 8E: **2/4 accepted generations**: one current answer accepted
  then deterministically formatted, and one raw historical answer. Two rejected
  laptop answers were templates. See [investigation](phase8e-final-discrepancy.md)
  and [measurements](results/phase8e-current-historical.json).
- Phase 8F.3: **0/6 accepted**, including two timeouts. See
  [report](phase8f3-contextual-integration.md) and
  [measurements](results/phase8f3-contextual-generation.json).
- Phase 8F.4: **0/6 full generation, 1/6 partial verified enrichment, 5/6 templates**.
  The retained chair-left-of-door sentence was already implied by baseline object
  positions; no new verified attributes or meaningful additional descriptive
  value were demonstrated. See [paired results](results/phase8f4-evidence-enrichment.json)
  and `scripts/validate_phase8f4.py`.

No accepted physical Samsung generation has been demonstrated. Arabic generation
is unsuitable; deterministic Arabic draft answers are not Arabic generation.
Historical physical validation remains incomplete. Public-fixture offline results
and simulated historical timing do not establish physical-device acceptance.
Recommend stopping this generative approach under the existing constraints.

Outstanding regression: the blocked-embedding case in
`test_current_view_critical_path.py::test_preview_and_completed_stages_remain_available_during_slow_inference[embedding]`
failed in a broader run and again in isolation. Its pre-existing status was not
established; it remains unresolved. Phase 8F.4 recorded 316 regression passes,
25 targeted passes (overlapping coverage, including two additional retrieval
cases), 51 PostgreSQL privacy/retention passes with one native-model test deselected,
and a passing dashboard typecheck. Earlier broader wording failures are recorded
in the Phase 8F.3 report. This checkpoint does not rerun experiments or resolve
these failures.

Credentials, actual environment files, private media, model weights, logs, scratch
files and unrelated reports are excluded from this checkpoint. Local model paths
are configuration references, not bundled models. Defaults remain grounded; this
checkpoint makes no further functionality changes or performance adjustments.
