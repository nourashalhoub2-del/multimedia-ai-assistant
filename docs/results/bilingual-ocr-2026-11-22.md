# Local bilingual OCR validation — 2026-11-22

English and Arabic OCR passed real-model tests on generated signs. This is a
small synthetic baseline, not a certification of camera-photo accuracy or live
phone latency. Bilingual phone streaming has not been tested in this change.

## Inspection and minimum implementation

The existing `VISION_OCR_SECONDARY_REC_MODEL_DIR` setting already selected two
recognizers, but `BilingualOcrEngine` ran two complete detector/orientation/OCR
pipelines. `VisionRuntime` still normalized with only the primary language,
which could reject Arabic output. `read_latest_text` then re-sorted fragments
left-to-right, overriding the existing RTL-aware `reading_order` function.

The runtime now uses one `PaddleOcrEngine` with an optional recognition-only
`paddleocr.TextRecognition` model. The English pipeline runs detection,
orientation and English recognition once. Public result polygons are rectified
with the existing OpenCV dependency; Arabic recognition runs on those crops.
No PaddleX private predictor is accessed or replaced. Recognition threshold zero
preserves regions that the English model cannot read; normal evidence confidence
filtering still applies after merging. Both configured primary-language choices
anchor bilingual processing to the English pipeline. Single-language mode keeps
its existing inference path.

Language selection is independent of the question/answer language. Both
recognizers read each detected crop because high English confidence cannot
reliably identify Arabic. Blank frames do not invoke the second recognizer.
The existing 5-second sampled OCR cadence and serialized inference are unchanged.

The first generated run failed four cases. Diagnosis showed the existing
orientation classifier flipping upright Arabic: `الباب مغلق` scored 0.403
upside-down versus 0.958 upright. The implementation retries the opposite
orientation only when Arabic recognition scores below 0.8, without rerunning
detection or orientation classification. It selects the more confident reading.

One candidate is kept per shared region: confident Arabic script wins over
English transliterations; otherwise the English model's reading is retained.
Normalization accepts both loaded languages. Read text uses the existing
RTL-aware row ordering. Pure Arabic Unicode strings and English word order are
not reversed. For simple inline mixed text, Arabic model script runs are
converted from image order into an Arabic-base logical order, retaining letters
and word order inside each run.

The public recognition API was checked against the installed package source and
the [official PaddleOCR recognition documentation](https://github.com/PaddlePaddle/PaddleOCR/blob/v3.4.0/docs/version3.x/module_usage/text_recognition.en.md).

## Environment and local assets

- Python: `C:\viewsense-models\backend-demo312\Scripts\python.exe` (3.12).
- PaddleOCR 3.4.0, PaddleX 3.4.0, PaddlePaddle 3.3.1, Pillow 11.3.0,
  OpenCV 4.10.0; CPU, MKL-DNN disabled; OMP/MKL thread environment set to 1.
- Model parent: `D:\viewsense-models\ocr\paddlex-cache\official_models`.
- Models: `PP-OCRv5_mobile_det`, `en_PP-OCRv5_mobile_rec`,
  `arabic_PP-OCRv5_mobile_rec`, `PP-LCNet_x1_0_textline_ori`.
- No dependency installation/upgrade or model download. Model-source checks
  disabled and `HF_HUB_OFFLINE=1` during validation. `pip check` passed.
- Arial signs generated using Windows GDI+ shaping because this Pillow build has
  no libraqm. No private photos, camera captures or model weights were added.

## Real-model accuracy and latency

Final combined pytest run: **13 passed, 2 warnings in 113.31 seconds**.
Nine bilingual tests comprise seven sign checks, the existing four-case English
fixture set under bilingual processing, and the real authenticated upload/Read
text API test. The other four tests are the original YOLO ONNX smoke/scene and
English OCR sign/upload tests. They all still pass.

All seven sign checks had **0% character error rate**. All four repetitions of
each input produced the same text. No shared-region duplicate output was found.
Original English `EXIT`, `OPEN`, `EXIT OPEN`, and blank cases remained exact.

| Generated input / recognized text | English-only median ms | Bilingual median ms |
|---|---:|---:|
| `DOOR CLOSED` | 1135.33 | 1379.09 |
| `الباب مغلق` | 1133.75 (incorrect `1`) | 1627.91 |
| English row `DOOR CLOSED`, Arabic row `الباب مغلق` | 1641.44 (Arabic missing) | 2410.86 |
| Shared row `EXIT` / `خروج` | 1635.49 (Arabic incorrect) | 2377.05 |
| Inline `الباب CLOSED` | 1120.06 (Arabic missing) | 1424.86 |
| RTL/top-to-bottom `الدخول الخروج الاستقبال` | 2352.34 (empty) | 2848.32 |
| Blank | 948.31 | 841.22 |

Each median uses three warm inference calls after one first per-case call.
Times include adapter processing/normalization, not model construction, network,
YOLO, video decoding, or phone-to-answer latency. Models run sequentially; this
is not a randomized or statistically powered benchmark. System load affects the
measurements. Raw first-call/warm samples, output, scores and normalized boxes
are in [the JSON report](bilingual-ocr-2026-11-22.json).

The real HTTP test verified bilingual `ocr_languages: ["ar", "en"]`, mixed
evidence through upload and Read text, Arabic fragment order through both APIs,
401 without authentication and 403 without camera consent.

## Focused regression checks

**201 passed, 1 warning in 12.47 seconds**:

```text
tests/test_bilingual_ocr.py
tests/test_frame_ingestion_api.py
tests/test_vision_runtime.py
tests/test_vision_providers_fake_runtime.py
tests/test_vision_pipeline.py
tests/test_capabilities_and_runtime.py
tests/test_security_route_inventory.py
tests/test_session_isolation_matrix.py
tests/test_sequential_inference.py
tests/test_livekit_frame_sampler.py
```

These include one full pipeline construction/pass, recognition-only retries,
both configured primary languages, English fallback after secondary inference
failure, punctuation guards, Read text RTL and English ordering, and existing
auth/consent/isolation/cadence tests. Warnings were the existing Starlette/AnyIO
deprecation and optional Paddle ccache warning. `git diff --check` passed.

## Local demo configuration

Only after the successful tests, the external local scripts were updated:

- `C:\viewsense-models\backend-demo312\start-viewsense-demo.cmd`
- `C:\viewsense-models\backend-demo312\verify-viewsense-demo.cmd`

Their original contents are preserved beside them as `.before-bilingual.bak`.
The verifier now sets the Arabic test model path and includes the nine bilingual
tests alongside the four original tests. The launcher defaults to English and
sets the secondary Arabic model only with `VIEWSENSE_DEMO_BILINGUAL_OCR=1`.
Both launcher branches were checked with the server command replaced by
configuration assertions: bilingual `False` by default, `True` with opt-in,
and OCR cadence 5000 ms in both cases. No service was launched by that check.

To opt in for the next local backend launch from PowerShell:

```powershell
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '1'
& 'C:\viewsense-models\backend-demo312\start-viewsense-demo.cmd'
```

To repeat the same 13 model/API checks and the dependency consistency check:

```powershell
& 'C:\viewsense-models\backend-demo312\verify-viewsense-demo.cmd'
```

Stop the existing backend through its normal owner-controlled process before
launching another on port 8000. To return to English, remove this environment
variable before the next launch. No running server was restarted here.
Tracked production defaults and `.env.example` remain unchanged.

## Limitations and follow-up

- Phone camera accuracy, motion blur, lighting, longer signs, memory usage, and
  full live-session contention still require measurement. Keep bilingual mode
  opt-in for that test; 1.38–2.85 seconds on these signs fits the 5-second OCR
  cadence but does not establish a live latency guarantee.
- Recognition-only orientation retries are heuristic. Wrong confident readings
  can still occur; confidence is not a calibrated cross-language probability.
- Inline correction assumes Arabic paragraph direction and letter/space script
  runs. Punctuation, digits, diacritics, and ambiguous English-base inline
  layouts are left uncorrected and are not certified by these fixtures. Across
  separate boxes, existing row direction uses the majority of strong characters.
- This uses local PaddleOCR 3.x APIs; bilingual mode refuses 2.x rather than
  silently running two full pipelines. The new generated-sign test renderer is
  Windows-specific and skips outside Windows; unit tests remain portable.
- A secondary inference failure falls back to English and logs only a generic
  warning. Capabilities report configured languages, not per-frame language
  success; check the returned evidence instead of treating capabilities as an
  accuracy claim. Invalid secondary model configuration fails closed.
- No auth, consent, storage, retention or privacy policy was changed. Existing
  unrelated Flutter working-tree changes were preserved. Nothing was committed
  or pushed.

## Changed project files

All paths below are relative to the exact workspace root
`C:\Users\HP\Desktop\multimedia-ai-assistant`.

- `backend/app/services/vision/adapters.py`: shared recognition, rectified crops,
  selective orientation retry, mixed-run handling, merge policy and cleanup.
- `backend/app/services/vision/factory.py`: local secondary-path validation,
  shared adapter construction and loaded-language normalization.
- `backend/app/services/vision/ingestion.py`: RTL-aware Read text ordering.
- `backend/tests/test_bilingual_ocr.py`: wiring/merge/order/fallback regressions.
- `backend/tests/test_frame_ingestion_api.py`: Read text row-order regression.
- `backend/tests/integration/test_bilingual_ocr_real.py`: real accuracy/timing,
  English regression and authenticated upload/Read text tests.
- `backend/tests/fixtures/render_bilingual_signs.ps1`: generated signs.
- `docs/RUNBOOK-live-vision-test.md`: optional bilingual local configuration.
- `docs/results/bilingual-ocr-2026-11-22.md` and `.json`: this report and raw results.
