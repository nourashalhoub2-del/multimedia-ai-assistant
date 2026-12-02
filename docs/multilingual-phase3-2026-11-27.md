# Multilingual demo Phase 3 — 2026-11-27

Branch `feature/multilingual-demo`; protected checkpoint `6ef5c65` resolves unchanged.

Physical follow-up: Phase 3 is completed with user-reported Samsung results of
12 passed, 1 partial and 1 untested. See the
[multilingual checkpoint](multilingual-demo-checkpoint-2026-11-27.md) for working
configuration and unresolved physical limitations. The handoff below records
the earlier implementation stage; it is superseded by that physical report.

## Change

Only the external `C:\viewsense-models\backend-demo312\start-viewsense-multilingual.cmd` behavior changed: replace its unconditional `VIEWSENSE_DEMO_BILINGUAL_OCR=0` with `if not defined VIEWSENSE_DEMO_BILINGUAL_OCR set "VIEWSENSE_DEMO_BILINGUAL_OCR=1"`. Its adjacent comment now describes bilingual default and explicit English-only override. Probes executed all launcher configuration statements with the server command replaced by echo: unset/1 selects English plus `D:\viewsense-models\ocr\paddlex-cache\official_models\arabic_PP-OCRv5_mobile_rec`; 0 selects English alone. All preserve 5000 ms OCR cadence and draft Arabic answers. The before/after copies are under `tmp/phase3/launcher-{before,after}.cmd`.

No production backend or Flutter code needed changes. Existing shared detection, recognition-only Arabic pass, orientation retry, confidence filtering, cross-language region merge and RTL row ordering already work when enabled. Existing Phase 2 localization edits are preserved. Speech/detection/embedding models, warnings, scheduling, queue limits, freshness, video and dependencies are unchanged. No downloads, commit, push, merge or service restart.

English launchers remained byte-identical to the start of this phase (SHA-256):
- `start-viewsense-demo.cmd`: `b9ef3bcced9634ea00a68cb749ef5401847c3ca952b6b7e9cf9955258f9eccd5`
- `start-viewsense-yoloworld.cmd`: `3bdbbef49e881cbe590d36660262a859ec5d10d7b92cab49635689d7a0e7ea6e`

## Focused validation

- Backend: 217 passed (bilingual OCR, vision pipeline, frame API, live OCR freshness, sequential inference, LiveKit sampler, Arabic routing, proactive warnings).
- Real OCR/API: final result below. Seven generated signs include English, Arabic, separate mixed rows, mixed row, inline mixed runs, Arabic RTL/top-to-bottom layout and blank. Four existing English fixtures also run. Four repetitions per sign; confidence/normalized box bounds and unique region output checked.
- Real HTTP upload, current observations and explicit `/read-text` preserve Arabic Unicode, order and boxes, with authentication and consent checks. `/read-text` returns original OCR evidence and has no answer-language parameter.
- Real Arabic OCR evidence reaches typed `/questions` and `/voice-questions` in both selected answer languages. Controlled STT isolates route correctness from dialect recognition; device-TTS fallback spoken text contains the actual Arabic. Voice answer wrappers localize; recognized sign text is not translated.
- Flutter: 19 overlay/voice tests passed; additional Read text button results below. Arabic JSON survives to bounding-box painting under LTR and RTL. The button deliberately speaks each OCR-language group, including Arabic while English UI is selected; Arabic UI does the same. This is distinct from voice-question answer-language selection.
- New backend tests reject NaN, infinity, out-of-range and boolean confidence in both languages; preserve NFC Arabic and remove bidi controls; drop low confidence. Existing joiner, row order, merge, secondary failure and freshness regressions pass. Read text retains its stricter 0.6 evidence threshold.
- Only project test files changed: `backend/tests/test_bilingual_ocr.py`, `backend/tests/integration/test_bilingual_ocr_real.py`, `frontend/mobile_flutter/test/live_detections_test.dart`, `frontend/mobile_flutter/test/camera_b3_findings_test.dart`. This report and two JSON measurements are new.

## Real model contention

Raw measurements: [contention JSON](results/bilingual-ocr-phase3-contention-2026-11-27.json). Replay used real YOLO-World, PaddleOCR, CLIP and unchanged Tiny, a generated mixed sign, single in-flight frame, 1 Hz arrival ticks and OCR at least 5 seconds apart. A real 2.025-second English audio fixture asked “What does the sign say?” with Arabic answer language, through the production voice orchestrator/QuestionService. No fake inference timing, model/thread changes, server, LiveKit or phone. Final contention run was isolated from the OCR test process.

| Measurement | English only | Bilingual |
|---|---:|---:|
| Concurrent voice answer ms | 4940.13 | 6281.21 |
| Voice wait on inference gate ms | 1760.15 | 2945.50 |
| OCR during first concurrent frame ms | 1763.14 | 2947.67 |
| First full frame ms, including voice gate contention | 6596.79 | 7917.27 |
| Completed frames / 12 arrival ticks | 3 | 2 |
| Arrival ticks skipped while frame busy | 9 | 10 |
| Replay elapsed ms, including final drain | 12670.08 | 11398.83 |
| Maximum simultaneous heavy calls | 1 | 1 |

Bilingual idle voice: 3304.28 ms; concurrent voice: 6281.21 ms. Both returned actual `DOOR CLOSED` and `الباب مغلق` with Arabic answer wording. No step failed. English idle voice includes cold initial frame expiration and is not a warm answer-quality baseline; its concurrent answer correctly used fresh English OCR. The cold frame was rejected by existing freshness policy. Synthetic white signs flag overexposure; this was preserved, not suppressed. The replay has no live partial-frame callback or production sampler queue, so its skipped ticks are harness measurements, not claimed phone/LiveKit drop counters. Both modes already exceed 1 Hz for full frames. One short replay per mode cannot establish throughput guarantees or a stable percentage regression.

## Limits and physical handoff

Generated high-contrast signs establish a repeatable baseline, not camera accuracy. Native-speaker review, phone font shaping, audible TTS, long/dense signs, digits/diacritics/punctuation, English-base inline ambiguity, lighting/blur/rotation and live streaming contention remain physical checks. Cross-recognizer confidence is not calibrated. Secondary failure may fall back to English while capabilities still advertise configured Arabic. Lebanese transcription is unchanged. No typed UI was added.

Stop the existing backend with Ctrl+C in its owning terminal; keep LiveKit running. From PowerShell:

```powershell
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '1'
$env:VIEWSENSE_DEMO_MILD_BLUR = '0'
$env:VIEWSENSE_DEMO_ROTATION_RETRY = '0'
& 'C:\viewsense-models\backend-demo312\start-viewsense-multilingual.cmd'
```

Create a new phone session and check `ocr_languages` is `["ar", "en"]`. No app rebuild is required (production Flutter code is unchanged). Test English/Arabic/mixed signs, boxes, button reading, English/Arabic voice answers, warnings and continuous detection while asking questions. For English-only OCR, set the bilingual variable to `0` and run the same launcher after stopping the backend. Stop here for physical testing.

## Final isolated OCR accuracy and latency

11 real OCR/API tests passed in 81.71 seconds; 0% CER on all seven generated cases. All four repetitions agreed and the four existing English fixtures passed. Latency uses three warm samples after one first call per sign/mode; includes recognition and normalization, excludes model construction, video, transport, detection and embedding. Original first-call/warm samples, text, boxes and confidence are in [OCR JSON](results/bilingual-ocr-phase3-2026-11-27.json).

| Sign | Recognized bilingual text | English-only median ms | Bilingual median ms |
|---|---|---:|---:|
| english | DOOR CLOSED | 683.92 | 805.92 |
| arabic | الباب مغلق | 680.69 | 1002.95 |
| mixed_lines | DOOR CLOSED الباب مغلق | 1161.5 | 1827.01 |
| mixed_row | EXIT خروج | 1223.55 | 1764.3 |
| mixed_inline | الباب CLOSED | 835.21 | 953.03 |
| arabic_order | الدخول الخروج الاستقبال | 1488.52 | 1928.27 |
| blank |  | 545.35 | 648.19 |

Final Flutter result: 21 passed (19 overlay/voice + 2 explicit Read text button checks). Final git diff --check passed. Existing Starlette/AnyIO and optional Paddle ccache warnings remain. All model inference was local/offline; no backend or phone session was started or restarted.
