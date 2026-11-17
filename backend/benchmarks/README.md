# ViewSense measurement harness (Tasks 63, 64)

Measures **speed**, **search quality** and **answer accuracy** and writes a
Markdown report plus raw JSON to `docs/results/`.

```bash
cd backend
python -m benchmarks.run --providers mock                # harness check, no models
python -m benchmarks.run --providers real --iterations 5 # uses existing env flags
```

| Option | Default | Meaning |
|---|---|---|
| `--providers` | `mock` | `mock` = deterministic stand-ins; `real` = providers from `.env` |
| `--out` | `docs/results/` | Output directory (`benchmark-<providers>-<UTC date>.md/.json`) |
| `--iterations` | `10` | Speed loops over 5 scene images / the audio clip |

## What is measured

- **Speed**: p50/p95/mean/max per stage and process peak RSS. Covers decode/preprocess,
  detection, OCR and embedding (from `VisionPipeline.process_frame` timings), DB write
  and retrieval (`VisualMemory.record` / `search_similar`), VLM (one call per golden
  question), end-to-end `QuestionService.answer_question`, STT and TTS.
- **Search quality**: recall@1, recall@5 and MRR for image-anchored semantic
  retrieval. The gallery is Pillow-drawn scenes plus `tests/fixtures` OCR images. Each
  query is a perturbed copy of one gallery item (`data/retrieval_scenes.json`).
- **Answer accuracy**: 20 golden questions (`data/golden_qa.json`) answered through
  `QuestionService`, scored by `scoring.py` as `grounded_correct`, `correctly_uncertain`,
  `hallucinated`, `overconfident`, `missed`, `wrong` or `unsafe_wording`.

## Real providers

`--providers real` builds providers through the production factories from the
existing flags (`VISION_DETECTOR`, `VISION_OCR`, `EMBEDDING_PROVIDER`, `VLM_PROVIDER`,
`STT_PROVIDER`, `TTS_PROVIDER`, `VISUAL_MEMORY_BACKEND`). Any stage that is not
configured, or whose local files or runtime are missing, is reported as **NOT RUN**
with a reason. It is never replaced by a mock. If a VLM falls back to templates
on every call, its accuracy is reported as NOT RUN, not scored.

Nothing is downloaded, no media is written, and reports record only model file
names, never full local paths. Quantization is recorded where the provider exposes
it (STT `compute_type`); otherwise it shows as `—`. For Task 64, add the quantization
of each VLM by hand in `docs/results/` until the providers report it.
