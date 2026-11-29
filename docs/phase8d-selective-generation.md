# Phase 8D — one bounded acceptance experiment

**Decision: retain six seconds and grounded mode. No experimental server launcher
is justified.** The experimental eight-second deadline and 16/24-token limits
exist only in test-process wrappers; application safeguards and the stable
launcher were not edited in this phase.

The complete run took 194.982 seconds (300-second between-call wall budget).
It loaded the existing YOLO-World, bilingual PaddleOCR, OpenCLIP, Whisper tiny
and SmolVLM together, using the stable launcher's existing CPU/thread settings.
All configured components reported ready. No server, phone or production
database was activated; PostgreSQL work used uniquely owned synthetic sessions
in the existing fingerprint-gated test database, without table resets.

## Actual measurements

The matrix ran 16 real calls: 6/8 seconds × 16/24 tokens × current/historical
descriptions × office/laptop fixture seeds. Historical questions use generic
latest-image retrieval; equal synthetic capture timestamps can select another
eligible seed by the existing observation-ID tie-break. `seed_fixture` describes
the seeded input, not an asserted identity for the image selected by retrieval.
Every invoked model received real image tensors, shape `[1, 1, 3, 512, 512]`,
and the selected image's associated metadata. This limitation does not change
the zero-acceptance result, but this run is not a balanced historical image-
recognition benchmark. No repeat or further model tuning was performed.

| Matrix stage | Measured range |
|---|---:|
| Historical candidate retrieval | 3.667–12.026 ms |
| Authorized JPEG/snapshot SQL, aggregated per call | 61.048–121.237 ms |
| Historical JPEG decode | 0.789–1.570 ms |
| Runtime preprocessing before native generation | 105.439–147.552 ms |
| Processor subset of preprocessing | 104.845–139.068 ms |
| VLM inference-gate queue | 0.0069–0.0130 ms |
| Native generation, six-second group | 7.050–7.405 s |
| Native generation, eight-second group | 7.880–7.953 s |
| Whole question, six-second group | 7.170–7.625 s |
| Whole question, eight-second group | 8.009–8.224 s |
| Answer verification | Not reached: every real call timed out |

Six seconds produced one token (`In`); eight seconds produced 5–9 tokens, e.g.
`In this image, there is a laptop placed`. Neither 16 nor 24 output tokens
yielded an accepted answer. Native generation dominates; retrieval/decoding
does not explain the timeout. The cooperative deadline can overrun inside a
native CPU operation. During the two invalidation trials, whole-call latency
reached 8.484 and 9.452 seconds despite the eight-second deadline.

**Acceptance:** zero accepted raw generations, zero formatted generations,
20 timeouts/template fallbacks across matrix, contention and invalidation trials.
Raw fragments are recorded separately from final templates. No template or
controlled-output test is counted as real generation success. Existing grounding
was not weakened to accept truncated text. Verification-after-success timing
and successful-generation privacy races remain unmeasured.

## Combined services and concurrent work

Combined backend-service process peak working set was **2988.055 MiB (2.918 GiB)**,
including all five model families above. This excludes other running processes
and is not a production-server or phone RAM measurement. Component setup took
11.318 s for vision construction, 12.898 s for its first warm frame, 3.040 s for
speech loading and 2.402 s for SmolVLM loading; these are sequential measured
stages, not an API startup SLA.

Two contention trials submitted real detection/OCR work while SmolVLM held the
existing shared gate. Fresh laptop frames completed in **10.430 / 10.279 s**;
detection including gate wait took **8.656 / 8.622 s**, OCR **1.418 / 1.358 s**,
and embedding **0.332 / 0.278 s**. Detection and OCR both reported `ok`.
Ordinary deterministic scene/object/count/safety Q&A during generation took
**0.536–5.832 ms**. A synthetic large-object event through the actual proximity
warning evaluator took **0.187 / 0.095 ms**, emitting one event each. This is
warning evaluation, not fresh-camera-to-warning latency: fresh warnings still
depend on the delayed detector. Phone sound/vibration/streaming was not tested.

Expiry (logical age 179→180 seconds) and actual PostgreSQL image-consent
revocation were triggered by a timer during real eight-second-budget inference.
Both calls timed out, returned no model answer, and expiry produced the empty-
evidence template. These checks do not establish post-success revalidation,
because no real generation passed the deadline. Existing controlled-output
privacy tests separately cover invalidation after successful inference.

## Tests and commands

The real experiment test passed its transport/fallback assertions; this is not
an answer-quality acceptance pass. Preservation/privacy checks: **54 passed,
1 real-model test deselected**. They cover deterministic Arabic, OCR, counts,
object confirmation, room-number and safety routes, plus PostgreSQL expiry,
revocation, deletion, capture changes and credential isolation. Their stubbed
accepted outputs are excluded from the real acceptance count. Initial combined
test collection encountered duplicate basenames; the runner now uses pytest's
`--import-mode=importlib`, with no dependency or application changes.

Exact commands (PowerShell, any working directory):

```powershell
& 'C:\viewsense-models\backend-demo312\Scripts\python.exe' -B 'C:\Users\HP\Desktop\multimedia-ai-assistant\scripts\run_phase8d_experiment.py'
& 'C:\viewsense-models\backend-demo312\Scripts\python.exe' -B 'C:\Users\HP\Desktop\multimedia-ai-assistant\scripts\run_phase8d_experiment.py' --checks
```

The runner loads the existing test credentials without printing them, enforces
the existing test database host/name/fingerprint gate, and uses fresh workspace
temporary directories. The first command is the bounded experiment; the second
runs preservation checks without actual model generation. Machine-readable raw
and final results: `results/phase8d-selective-generation.json`.

Stable launcher SHA-256 before/after this phase:
`cce803d68d273874f82adfa3a16bc540665f0f032901d79a9e4ded815f387244`.
No model/dependency changes, downloads, broad optimization, commits or pushes.
