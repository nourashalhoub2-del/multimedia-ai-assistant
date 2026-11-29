# Phase 8E — final bounded SmolVLM discrepancy investigation

## Confirmed outcome

The successful 8B *code/input configuration* no longer reproduces its recorded
2.956–3.608-second speed: standalone office/laptop calls now take **7.449 / 7.359 s**
and time out. The current dominant sensitivity is effective PyTorch CPU threading.
An isolated **four-thread scope around generation**, restored afterward, produces
full-stack current/historical answers in **2.791–3.457 s** with unchanged six-second
deadlines and 32-token caps. No application or stable-launcher settings were edited.

The exact historical reason 8B was fast cannot be proved retrospectively: 8B did
not record the effective thread count at model entry, process CPU time, free RAM,
or host scheduling state. Its loader nominally set one thread. This report does
not claim OCR altered the standalone 8B run, or that a particular host throttle
has been proved. The reconstructed one-thread calls use **3.359–3.500 process CPU
seconds** but **7.359–7.449 elapsed seconds**; the extra elapsed time is real, but
its OS/scheduling/native-runtime attribution remains unresolved. A read-only
Windows current-job CPU query succeeded with control flags/rate zero, so it did
not establish an explicit CPU hard cap.

## Matched inputs and individual differences

Three fresh child processes completed the fixed study: plain reconstructed 8B,
stable thread-environment settings, then cumulative model loading. There were
16 diagnostic generations, followed by four integrated validation calls. No
additional deadlines or models were introduced, and no tuning sweep followed.

- Same existing model and interpreter: torch `2.15.0+cpu`, Transformers `4.57.6`,
  CPU float32, greedy `do_sample=False`, 32 tokens / six seconds. The shorter-output
  counterfactual changes only the cap to 16.
- Office/laptop/sign fixtures are the same 512×341 RGB thumbnails. Original RGB
  SHA-256 values match the saved 8B report exactly. No private images are used.
- Every diagnostic call contains a `[1,1,3,512,512]` pixel tensor, **64 `<image>`
  tokens**, and runtime image splitting **false**. The checkpoint's on-disk
  splitting default is true, but the existing runtime overrides it before use;
  there is no measured tile/token explosion in either reconstructed path.
- Scene prompts contain **251 user-text characters / 127 total input tokens**,
  including the existing untrusted-observations, uncertainty, language and
  no-navigation instructions. Adding reliable `chair` metadata gives
  **275 characters / 132 tokens**. Full current laptop metadata uses 135 tokens;
  filtered historical laptop metadata uses 132. Instructions are not removed.
- JPEG-only recompression: **7.394 s**, still 127 input/64 image tokens.
  This isolated counterfactual uses quality-70 Pillow JPEG encoding, not a
  PostgreSQL read; the final historical validation uses the actual anonymizer
  and exact PostgreSQL snapshot retrieval.
- Metadata-only change: **7.730 s**; 16-token-only limit: **7.791 s**;
  8D-style processor proxy alone: **7.524 s**. All time out. These differences
  do not explain a change from three seconds to seven seconds.
- Starting with `OMP_NUM_THREADS=1` and `MKL_NUM_THREADS=1`, versus unset as in
  reconstructed 8B, yields **7.543 / 7.585 s**. Both report one PyTorch compute
  thread and ten inter-op threads; startup environment alone does not restore speed.

## Model loading and effective threads

| Cumulative state | Effective compute threads | Office call | Result |
|---|---:|---:|---|
| SmolVLM alone, stable thread environment | 1 | 7.878 s | timeout |
| Add existing Whisper tiny | 1 | 7.587 s | timeout |
| Add existing YOLO-World | 1 | 7.502 s | timeout |
| Initialize/warm existing bilingual OCR | **10** | **5.700 s** | complete raw description |
| Add/warm existing OpenCLIP | 10 | 7.378 s | timeout |
| Reload SmolVLM after other models, as in 8D | **1** | 7.889 s | timeout |

OCR initialization changes the effective count observed on the calling thread;
the existing SmolVLM loader resets it to one. Ten threads are not a robust fix:
the OpenCLIP-resident state still times out. These observations establish
load-order/thread dependence, not a unique retrospective explanation of 8B.
The standalone failure also rules out PostgreSQL retrieval or other resident
models as *necessary* causes of the present slowdown. System available RAM was
about 2.3–2.5 GiB before additional models and about 1.2–1.6 GiB with them loaded.
The reload experiment transiently holds old/new model references; its higher
peak is not a steady-state memory requirement.

## One minimal correction, validated without weakening safeguards

Only one further setting was tested: four compute threads **inside the existing
heavy-inference gate**, restored to the previous count in `finally`. Existing
vision/OCR/OpenCLIP/Whisper models were loaded and warmed before SmolVLM, matching
the integrated load order. Application defaults and the stable launcher remain
unchanged. No 8-second override, prompt shortening, grounding relaxation or
additional timeout increase was used.

| Input | Seconds | Raw model result and decision | Returned source |
|---|---:|---|---|
| Current office | **3.024** | `In this image, there is a chair in the center.`; existing verifier accepts | **Formatted generation**: existing formatter returns only verified chair wording |
| Current laptop | **3.457** | Table/laptop description; `weak_object_cited` rejection | Grounded template, **not generation success** |
| Historical office JPEG | **2.791** | `In this image there is a chair.`; exact retained snapshot revalidated | **Accepted raw generation**, with historical age prefix |
| Historical laptop JPEG | **3.043** | Laptop-on-table description; `ungrounded_object` rejection | Grounded template, **not generation success** |

All four calls finish before six seconds; all receive 32-token caps and 64 image
tokens. The current and historical accepted answers cite the exact observation
and capture timestamp. Historical pixels come through real PostgreSQL anonymized
JPEG storage and existing authorization, consent, retention and snapshot checks.
The previous thread count is restored after all four calls. Combined validation
process peak working set is **3009.832 MiB**. The complete validation test took
38.43 seconds, including model setup, and passed its bounds/citation assertions.
The final acceptance assertions also require an accepted current result and an
accepted historical result; the saved measurements satisfy both.

There are **one accepted raw historical answer and one accepted-then-formatted
current answer**, not four successes. The diagnostic study's complete raw OCR-
thread-stage answer was not run through an answer provider and is not counted
as an accepted integration answer. Two rejected laptop answers demonstrate
preserved grounding restrictions, not missing timeout budget.

## Recommendation and limits

Retain the four-thread scope as an **opt-in candidate**, not a global process
thread change. Stable production behavior stays grounded. This phase adds only
the investigation script, opt-in validation test and result/report files; it
does not deploy the correction. Concurrent warning/detection responsiveness
with four threads was not measured in this final trial, so a production warning
latency claim would be unsupported. The existing gate, privacy/retention logic,
Arabic/OCR/count/object-confirmation/safety routing and grounding code are unchanged.

General reliable generative descriptions remain unmet: both laptop outputs were
correctly rejected, the historical sample is one accepted synthetic scene, and
8B's effective resource state was not recorded. Defer default integrated generation;
do not extend deadlines, weaken validation, or continue performance investigation.

Reproduction (existing Python, no installation):

```powershell
& 'C:\viewsense-models\backend-demo312\Scripts\python.exe' -B 'C:\Users\HP\Desktop\multimedia-ai-assistant\scripts\investigate_phase8e.py'
& 'C:\viewsense-models\backend-demo312\Scripts\python.exe' -B 'C:\Users\HP\Desktop\multimedia-ai-assistant\scripts\investigate_phase8e.py' --validate
```

The main study gives each of three fresh workers a 150-second ceiling. Validation
uses four real calls with unchanged six-second cooperative generation deadlines
and the existing fingerprint-gated test database, creating/deleting only uniquely
owned synthetic sessions. Measurements: `results/phase8e-discrepancy.json`, its
three worker JSONs, and `results/phase8e-current-historical.json`.

Stable launcher SHA-256 remains
`cce803d68d273874f82adfa3a16bc540665f0f032901d79a9e4ded815f387244`.
No downloads, dependency/model/GPU changes, commits or pushes.
