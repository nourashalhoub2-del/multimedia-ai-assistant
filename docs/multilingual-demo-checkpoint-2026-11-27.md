# Multilingual Samsung demo checkpoint — Phase 3 completed

Branch: `feature/multilingual-demo`. Protected English checkpoint: `6ef5c65`.
This saves the existing Phase 2 Arabic localization/routing changes and Phase 3
bilingual OCR validation. Checkpoint preparation changes documentation and adds
a sanitized launcher template only; it does not change running functionality.

## Physical Samsung results

User-reported result: **12 passed, 1 partial, 1 untested** (14 checks).
The individual mapping of all 14 checks and the identity of the untested check
were not supplied; no additional pass or test assignment is inferred.

Working in this physical run:

- English and Arabic OCR, with text bounding boxes.
- Read text button and voice reading.
- Arabic spoken answers.
- Continuous object detection.
- Historical retrieval.
- Automatic warning beep and spoken warnings.

These observations do not imply every language/mode combination passed.
The remaining limitations reported in the same run are:

1. Arabic OCR recognition/playback is inconsistent in English mode.
2. Mixed-language OCR misses words and digits, including `Room 205`.
3. Lebanese Arabic speech transcription is incorrect.
4. Targeted Arabic historical questions can return generic object history.
5. Counting intent remains inconsistent.

These remain unresolved at this checkpoint. General historical retrieval working
does not establish reliable targeted Arabic history. Generated-sign accuracy
does not override these physical findings. This is not a navigation-safety claim
or general certification of Arabic, OCR, speech or other devices.

## Working launcher configuration

Working local launcher:
`C:\viewsense-models\backend-demo312\start-viewsense-multilingual.cmd`.
Its complete explicit configuration is preserved in the
[sanitized template](../scripts/start-viewsense-multilingual.cmd.example).
Only the repository/Python/model roots and LiveKit network address are
parameterized. The template does not contain credentials, weights or media.
It was copied from the working launcher without executing it.

| Component | Checkpoint configuration |
|---|---|
| Backend | Existing Python 3.12 environment; Python `-B`, uvicorn `app.main:app`, `0.0.0.0:8000`, `--no-proxy-headers` |
| Auth/streaming | Development, enforced session auth; LiveKit room control, streaming, ingestion, sampler and worker enabled |
| Detection | `yolo_onnx`, CPU YOLO-World `yolo-world/yolo-world-s.onnx`, threshold `0.35`, one vision thread |
| OCR | `paddleocr`, English primary, `PP-OCRv5_mobile_det`, `en_PP-OCRv5_mobile_rec`, `PP-LCNet_x1_0_textline_ori`; MKLDNN disabled |
| Arabic OCR | `VIEWSENSE_DEMO_BILINGUAL_OCR=1`, secondary `arabic_PP-OCRv5_mobile_rec`; unset defaults to `1`, explicit `0` restores English-only OCR |
| Embeddings | CPU OpenCLIP `ViT-B-32`, `openclip/open_clip_pytorch_model.bin`, 512 dimensions |
| Answers | `VLM_PROVIDER=grounded`, `ARABIC_ANSWER_DRAFT_ENABLED=true`; Arabic remains draft |
| STT | `faster_whisper`, **multilingual Tiny** `speech/faster-whisper-tiny`, `STT_MODEL_SIZE=tiny`, CPU, int8 |
| TTS | Backend `TTS_PROVIDER=none`; spoken output uses mobile/device playback |
| Sampling/admission | `FRAME_MIN_INTERVAL_MS=1000`, `LIVEKIT_SAMPLE_INTERVAL_MS=1000`, `FRAME_RATE_LIMIT_PER_MINUTE=60`, `LIVEKIT_OCR_INTERVAL_MS=5000` |
| Queues/concurrency | Ingest queue `1`, sample queue `1`, max concurrent frames `1`; serialized heavy inference retained; vision step timeout `30 s` |
| Mobile video | Existing Flutter publisher: `960x540`, `12 FPS`, single layer (`simulcast=false`), max bitrate `1500000` |
| Warnings | Proactive alerts enabled, proximity only; confidence `0.6`, possible confidence `0.35`, cooldown `20 s`, closed-door threshold `1.0`; obstacle list preserved verbatim in template |
| Disabled processing | Internal frame processing, image enhancement, mild-blur tolerance and rotation retry; retry interval retained at `5000 ms` |
| Privacy/storage | In-memory session registry/store/visual memory; purge on camera withdrawal; access-log redaction enabled |
| Offline/CPU | `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True`, `HF_HUB_OFFLINE=1`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1` |

Local model root: `C:\viewsense-models`; OCR/speech data root:
`D:\viewsense-models`. The Arabic model is
`D:\viewsense-models\ocr\paddlex-cache\official_models\arabic_PP-OCRv5_mobile_rec`.
Tiny is intentional for this multilingual checkpoint; do not substitute the
English checkpoint's Base.en model. Private LiveKit credentials and other
unlisted settings remain in the existing private environment/root `.env` and
repository defaults. The LAN address is parameterized in the saved template.
Admission rate and publisher FPS are not completed detector throughput.
In-memory history is lost on backend restart. No freshness limits were changed.

## Restart the existing installation

Stop the existing backend with Ctrl+C in its owning terminal; keep LiveKit
running. From PowerShell:

```powershell
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '1'
$env:VIEWSENSE_DEMO_MILD_BLUR = '0'
$env:VIEWSENSE_DEMO_ROTATION_RETRY = '0'
& 'C:\viewsense-models\backend-demo312\start-viewsense-multilingual.cmd'
```

Start a new Samsung session to refresh capabilities. `ocr_languages` should be
`["ar", "en"]`; select the desired UI/STT and answer language. Voice-answer
wording follows answer language; Read text preserves recognized text and speaks
each fragment's language. The physical English-mode inconsistency remains.

To use the sanitized repository template instead, set its external inputs:

```powershell
$env:VIEWSENSE_DEMO_PYTHON = 'C:\viewsense-models\backend-demo312\Scripts\python.exe'
$env:VIEWSENSE_DEMO_MODEL_ROOT = 'C:\viewsense-models'
$env:VIEWSENSE_DEMO_DATA_ROOT = 'D:\viewsense-models'
$env:VIEWSENSE_DEMO_LIVEKIT_URL = 'ws://<LIVEKIT-HOST>:7880'
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '1'
$env:VIEWSENSE_DEMO_MILD_BLUR = '0'
$env:VIEWSENSE_DEMO_ROTATION_RETRY = '0'
```

Replace `<LIVEKIT-HOST>` with the working host and provide existing private
LiveKit credentials through the normal environment. Save a local runnable copy
beside the `.cmd.example` under `scripts/`, then run that `.cmd`; keep its
repository-relative backend location. No services were launched for this save.

## Validation provenance and saved scope

No tests were run during checkpoint preparation, as requested. Previously
recorded Phase 3 results were 217 focused backend tests, 11 real OCR/API tests
and 21 Flutter tests passed. Seven generated signs had 0% character error;
warm text OCR medians ranged from 0.81 to 1.93 seconds. These are synthetic
results, not the Samsung pass count. The short real-model replay measured
concurrent voice latency of 6.28 seconds bilingual versus 4.94 seconds English
only, with serialized inference; it is not a live phone throughput guarantee.

See [Phase 2](multilingual-phase2-2026-11-26.md),
[Phase 3 implementation and measurements](multilingual-phase3-2026-11-27.md),
[structured synthetic OCR measurements](results/bilingual-ocr-phase3-2026-11-27.json)
and [structured replay measurements](results/bilingual-ocr-phase3-contention-2026-11-27.json).
The JSON files contain synthetic evidence and aggregate measurements, not logs
or private physical-session captures. The Samsung findings above supersede the
earlier pending physical handoff.

Saved source covers existing Arabic intent/label routing, localized grounded
history and unsupported-language messages, raw transcript preservation, mobile
voice errors and the documented draft flag. Tests cover those changes plus
bilingual evidence, confidence/Unicode validation, boxes and reading routes.
Unrelated VLM/YOLO investigations, private `.env`, logs, temporary files,
models, recordings and private images are excluded. No functionality edits,
dependency installation, test execution, merge or push accompany this save.
