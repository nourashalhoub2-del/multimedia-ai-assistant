# Local VLM candidates for 8 GB CPU laptop (Task 42+)

**No weights downloaded.** Pick one after review; implementation can proceed without the checkpoint.

| Candidate | License | Size (indicative) | RAM (indicative) | Vision QA | Notes |
|-----------|---------|-------------------|------------------|-----------|--------|
| **SmolVLM-256M-Instruct** (HF, quantized INT8/INT4) | Apache-2.0 | ~250–600 MB quantized | ~1.5–2.5 GB | Yes (image+text) | Official plan Task 42; smallest practical VLM; fits sequential pipeline |
| **Moondream 0.5B** | Check model card | ~1–2 GB | ~2–4 GB | Yes | Secondary/benchmark (Task 43); tighter on 8 GB RAM |
| **Qwen2.5-VL-3B (LAN Ollama)** | Check model card | Multi-GB | **>8 GB** on laptop alone | Yes | Task 44 — **LAN PC only**, not primary on i7/8GB device |

**Recommendation for this laptop:** start with **SmolVLM-256M-Instruct** (quantized, CPU), integrated via existing `VlmProvider` + `QuestionService`, with honest high-uncertainty when evidence is weak.

Setup after approval: **`docs/smolvlm-model-setup.md`** (directory layout, env vars, opt-in pytest). Task **42** stays **PARTIAL** until `VIEWSENSE_REAL_SMOL_VLM=1` test passes.

**Selected and verified 2026-11-18:** the official, unquantized checkpoint `HuggingFaceTB/SmolVLM-256M-Instruct` at revision `d039ab0d4b9311b617e8ffec1d06c8464364aeb3` (BF16 weights, run as float32 on CPU). The pin, SHA-256 and measured results are in `docs/smolvlm-model-setup.md` and `docs/results/real-vlm-baseline-2026-11-18.md`. Measured peak RSS was 1.8 GB for the whole benchmark process; a model answer took 3–5 s on the i7-1255U. Quantized variants were not evaluated.
