# ViewSense blur and rotation — 2026-11-22

Both changes are local opt-ins, off by default. Existing bilingual/Flutter working-tree changes were preserved. No models/dependencies were downloaded, upgraded or retrained; no commits or pushes were made. The running demo was not restarted.

## A. Mild-blur tolerance

Inspection found **no blur-based frame rejection**: the pipeline already runs YOLO/OCR on blurry frames. `image_blurry` is an advisory based on normalized luma Laplacian variance below 0.08. Newest-frame sampling, consent and authentication gates are separate.

Evaluated six existing people-free, labeled 768×512 scenes: chair/door, bottle/cup, laptop, two English signs and an Arabic sign. Gaussian radii 0, 1.2 and 5 represent sharp, mild and severe synthetic blur. OpenCV unsharp masks (amounts 0.6/1.2), bilateral filtering and median denoising were screened. Moderate radius 2.5 was also screened for OCR.

| Blur | Baseline → chosen implementation: detected objects | False positives | Baseline detector median |
|---|---:|---:|---:|
| Sharp | 4/4 → 4/4 | 1 → 1 | 109.84 ms |
| Mild | 4/4 → 4/4 | 0 → 0 | 106.95 ms |
| Severe | 4/4 → 4/4 | 1 → 1 | 109.61 ms |

None of the four filters improved detection. Mild-blur OCR was already exact on all three signs. Unsharp 0.6 worsened one moderate Arabic sign from 0 to 0.167 CER. Severe `ROOM 204` had 0.25 CER without filtering; filter improvement on that one case does not establish general recoverability. The filter screen used one OCR call per case/method and three detection repetitions, not a broad accuracy study.

**Decision:** ship no new pixel filter. With `VISION_MILD_BLUR_TOLERANCE_ENABLED=true`, sharpness in [0.01, 0.08) adds `image_mild_blur`; the dashboard displays “Mild blur (some details may be unclear).” The original `image_blurry`, score and all pixels remain unchanged, so backend answers retain their existing uncertainty. Severe examples (0.0013–0.0027) keep the full warning; mild examples ranged 0.0202–0.1095. Four generic blur labels on six mild inputs become four qualified advisories; sharp and severe labeling is unchanged. This is warning qualification, not improved detection accuracy or recovered detail.

Paired quality assessment medians over the mild set were **11.21 → 10.92 ms** (seven repetitions per image); that difference is timing noise. No extra model inference or image enhancement is introduced. Existing `IMAGE_ENHANCEMENT_ENABLED` remains false in the demo.

## B. Selective rotated inference

Baseline probes established a benefit before implementation. Tests apply **2D counterclockwise image rotations**, after normal image decoding, and a horizontal flip. They do not simulate new 3D viewpoints. The flipped baseline already worked; no flip inference was added.

The optional ONNX wrapper retries only when no accepted detection reaches 0.75. This is a **retry trigger**, not a changed output threshold: existing per-class confidence settings and model scores are retained. It tries 90°, 180°, 270°, stops on a strong result, and selects one orientation's output rather than merging trials. Boxes are de-letterboxed first, then inverse-rotated into the original **decoded/upright camera coordinates**, before existing normalization. Original preview/OCR pixels are unaffected.

Work is bounded by a process-wide detector cooldown (5 seconds by default), at most three extra calls, and a 250 ms **soft retry budget**. One trial is always allowed; further trials do not start once the budget is spent. An active ONNX call cannot be interrupted, so this is not a hard deadline. Strong baseline frames and cooldown frames use one inference. No queues, sampler cadence or inference serialization were changed.

Final budgeted benchmark, three repetitions of every case; TP requires the right class and IoU ≥0.5 at confidence ≥0.35:

| Image transform | Baseline → improved TP / 4 | FP baseline → improved | Baseline → improved median ms |
|---|---:|---:|---:|
| Normal | 4 → 4 | 1 → 1 | 105.09 → 264.00 |
| 90° CCW | 1 → 4 | 1 → 1 | 105.56 → 422.42 |
| 180° | 1 → 4 | 1 → 1 | 103.69 → 372.97 |
| 270° CCW | 0 → 4 | 1 → 1 | 105.03 → 317.05 |
| Horizontal flip | 4 → 4 | 1 → 1 | 102.82 → 260.60 |

Total **10/20 → 20/20 TP; 5 → 5 FP** in each repetition. Medians include the three negative sign scenes as well as three object scenes; empty upright scenes can still trigger retries, explaining overhead in the normal/flip rows. Strong upright object frames required only one call. Overall FP equality hides per-scene changes: rotated bottle/cup scenes gain a duplicate-cup false positive, while rotated laptop scenes lose false TV detections. No claim of universal FP prevention is made.

The slowest orientation-set call was **641.80 ms**. A separate blank-frame run under contention measured **652.07 ms** initially, then one baseline call at seconds 1–4, and a new eligible burst at second 5 (**623.07 ms**). That run used only one extra call per eligible burst because the budget expired. Earlier unbudgeted bursts reached about 1.4 s, motivating the budget. These are local inference timings, not phone-to-dashboard latency guarantees.

## Checks, configuration and reproduction

- **227 backend regressions passed**, covering pixel-based inverse-coordinate tests on non-square/edge boxes, preserved scores/thresholds, early stopping, cooldown, slow-call budget, failure fallback, opt-in factory wiring, mild/severe warnings, existing auth/consent/isolation, inference serialization and newest-frame sampling.
- **3 real ONNX regressions passed**: 270° chair, bottle/cup and laptop recovery, scored against original-coordinate labels.
- **10 dashboard tests passed**; TypeScript `--noEmit` and `git diff --check` passed. Warnings were the existing Starlette/AnyIO deprecation and optional Paddle ccache warning.
- Existing Python: `C:\viewsense-models\backend-demo312\Scripts\python.exe`; YOLO: `D:\viewsense-models\yolo\yolov8n.onnx`. OCR used the existing four model directories beneath `D:\viewsense-models\ocr\paddlex-cache\official_models`. CPU ONNX threads=1; OCR MKL-DNN=false, OMP/MKL thread environment=1.

Local launcher: `C:\viewsense-models\backend-demo312\start-viewsense-demo.cmd`; backup: the same path plus `.before-robustness.bak`. Its four switch combinations were validated with the server command replaced by assertions: default-off, independent opt-ins, threshold 0.35, enforced auth, 1000 ms sampling, 5000 ms retry cooldown and disabled pixel enhancement.

For the **next** normal local launch, independently opt in:

```powershell
$env:VIEWSENSE_DEMO_MILD_BLUR = '1'
$env:VIEWSENSE_DEMO_ROTATION_RETRY = '1'
& 'C:\viewsense-models\backend-demo312\start-viewsense-demo.cmd'
```

Remove either switch before launching to disable that feature. Existing bilingual opt-in is unchanged. No tracked `.env` defaults changed.

From `backend`, reproduce the detection benchmark using the existing demo Python:

```text
python -B -m benchmarks.vision_robustness --model D:\viewsense-models\yolo\yolov8n.onnx --repeats 3 --improved --out report.json
```

Raw evidence: [filter/rotation baseline](vision-robustness-baseline-2026-11-22.json), [OCR filter screen](vision-blur-ocr-screen-2026-11-22.json), [unbudgeted experiment](vision-robustness-improved-2026-11-22.json), [final budgeted results](vision-robustness-budgeted-2026-11-22.json). Final quality timing fields were supplemented with seven paired repetitions through `measure_quality`.

## Changed files and remaining limitations

Paths below are relative to `C:\Users\HP\Desktop\multimedia-ai-assistant`:

- `backend/app/config.py`, `backend/app/services/vision/{decoder,factory,onnx_yolo}.py`: default-off settings, qualified blur advisory, bounded rotated inference.
- `frontend/dashboard/src/panels/dashboardView.ts` and `.test.ts`: qualified advisory text and tests.
- `backend/benchmarks/vision_robustness.py`, `backend/benchmarks/fixtures/robustness_labels.json`: reproducible measurements and manually reviewed object boxes.
- `backend/tests/test_vision_robustness.py`, `backend/tests/integration/test_vision_robustness_real.py`: focused synthetic and real-model regressions.
- This report and its four JSON evidence files.

Only three object scenes and three sign controls were used, all synthetic/self-made. “Door” is outside this model's COCO classes; visible dining tables are explicitly ignored in scoring. Other unmatched/duplicate detections count as FP. No new viewpoint coverage, real camera blur/noise robustness, arbitrary-angle rotation, multiple-session fairness, or end-to-end live throughput claim is supported. Low-texture sharp frames may still be flagged; Laplacian thresholds are heuristic and resolution/noise dependent. Confidence-based orientation choice can still select the wrong class or lose a weaker object. Budget/cooldown can skip a useful retry under load. Keep both features opt-in until a consented live-phone trial measures these limits.
