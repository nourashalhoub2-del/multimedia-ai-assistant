# ViewSense measurement harness (Tasks 63, 64)

Measures **speed**, **search quality** and **answer accuracy** and writes a
Markdown report plus raw JSON to `docs/results/`.

```bash
cd backend
python -m benchmarks.run --providers mock                # harness check, no models
python -m benchmarks.run --providers real --iterations 5 # uses existing env flags
python -m benchmarks.run --providers real --stages detection,ocr,embedding --dataset fixtures/real
```

| Option | Default | Meaning |
|---|---|---|
| `--providers` | `mock` | `mock` = deterministic stand-ins; `real` = providers from `.env` |
| `--out` | `docs/results/` | Output directory (`benchmark-<providers>-<UTC date>.md/.json`) |
| `--iterations` | `10` | Speed loops over 5 scene images / the audio clip |
| `--stages` | — | Comma-separated real-vision stages (`detection,ocr,embedding`) |
| `--dataset` | — | Benchmark-relative labelled dataset (for example `fixtures/real`) |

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

### Real vision baseline

When `--stages` and `--dataset` are supplied together, the harness runs only the
selected production vision providers over the labelled dataset. It reports:

- inference p50/p95/max and cumulative process peak RSS per stage;
- image-level detection precision/recall per label at the configured threshold;
- English and Arabic OCR CER, including degraded-image CER with and without the
  production EXIF-orientation/resize preprocessing plan;
- text→image and image→image recall@1, recall@5 and MRR;
- model file names, upstream revisions, SHA-256 hashes, and machine specs.

The committed `fixtures/real` set contains 30 synthetic/self-made images with no
people or faces. Missing runtimes or weights remain `NOT RUN: <reason>`.

### Real VLM answer baseline

```bash
cd backend
# once, in the vision environment (real YOLO + PaddleOCR; no image data is written):
python -m benchmarks.vision_evidence --dataset fixtures/real --out benchmarks/data/real_vision_evidence.json
# with VLM_PROVIDER=local_smol and SMOL_VLM_MODEL_PATH set:
python -m benchmarks.run --providers real --stages vlm --dataset fixtures/real
```

Every question goes through `QuestionService` with the configured real VLM. It runs two suites:

- **golden:** the 20 structured golden items. The VLM sees a rendered evidence card, because these items have no photographs.
- **real_vision:** the 30 fixture images with the committed real detector/OCR evidence, giving 66 questions:
  - read the sign / what is in front of me;
  - an absent object;
  - a safety question for each clean image.

The report gives:
- **Verdicts:** grounded-correct, correctly-uncertain, wrong, missed, hallucinated, overconfident and unsafe wording.
- **Answer source:** which component produced each answer (model kept, model rejected by verification, evidence gate, safety refusal, model failed).
- **Speed and memory:** p50/p95 for model calls and for all answers, model load time and peak RSS.

Missing weights, runtime or evidence are reported as `NOT RUN: <reason>`. The output is `docs/results/real-vlm-baseline-<date>.md/.json`.
