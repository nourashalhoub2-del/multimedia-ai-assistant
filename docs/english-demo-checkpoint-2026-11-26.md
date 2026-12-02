# Successful English Samsung demo checkpoint — 2026-11-26

Branch: `feature/final-demo-stabilization`. This records user-reported physical
Samsung results after switching the local Whisper checkpoint from Base to
**Base.en**. It is the latest English demo checkpoint; the earlier
[working QA record](working-qa-2026-11-26.md) describes a different run.

## Physical results

| Scenario | Result |
|---|---|
| Continuous detection | PASS |
| Repeated object questions | PASS; third repetition not tested |
| Object presence questions | PASS |
| OCR button | PASS |
| OCR voice question | PASS |
| Historical questions | PASS |
| Warning beep | PASS observed; intermittent delivery remains PARTIAL |
| Spoken warning | PASS |
| Object counting | PARTIAL: correct count, unnecessarily uncertain wording |
| Third repeated question | UNTESTED |
| Scene change | UNTESTED in this run |

These observations are specific to this English device session. The earlier
scene-change pass does not verify this configuration. Counting wording and
intermittent beeps remain unresolved. This is not a navigation-safety claim or
validation of Arabic, other devices, or general model accuracy.

## Runtime preserved

The working external launcher is `start-viewsense-yoloworld.cmd`. Its settings
were read during checkpoint preparation, without starting it. A complete copy
of its settings with machine paths and LAN address parameterized is preserved in
[`scripts/start-viewsense-yoloworld.cmd.example`](../scripts/start-viewsense-yoloworld.cmd.example).
The template retains the existing optional switches; keep all three at `0`
for this checkpoint. No dependencies or model files are included.

| Component | Checkpoint configuration |
|---|---|
| Backend | Existing Python 3.12 demo environment; uvicorn `app.main:app`, `0.0.0.0:8000`, `--no-proxy-headers`, Python `-B` |
| Streaming/auth | Development mode, enforced session auth, LiveKit room control, streaming/frame ingestion/sampler/worker enabled |
| Detector | CPU YOLO-World `yolo-world/yolo-world-s.onnx`, `yolo_onnx`, minimum confidence `0.35`, one vision thread |
| OCR | PaddleOCR, English primary only; `PP-OCRv5_mobile_det`, `en_PP-OCRv5_mobile_rec`, `PP-LCNet_x1_0_textline_ori`; MKLDNN off |
| Embeddings | CPU OpenCLIP `ViT-B-32`, 512 dimensions, `openclip/open_clip_pytorch_model.bin` |
| Answers | `VLM_PROVIDER=grounded` |
| Speech recognition | `faster_whisper`, local `speech/faster-whisper-base.en`, CPU, int8; `STT_MODEL_SIZE=base` |
| Speech output | Backend `TTS_PROVIDER=none`; reported spoken warning is mobile playback, not evidence of backend Piper |
| Admission/sampling | `FRAME_RATE_LIMIT_PER_MINUTE=60`, minimum interval and LiveKit sampling `1000 ms`; OCR every `5000 ms` |
| Queues/concurrency | Ingest queue `1`, sample queue `1`, maximum concurrent frames `1`; vision step timeout `30 s` |
| Flutter publisher | `960x540`, `12 FPS`, single layer (`simulcast=false`), max bitrate `1500000` |
| Warnings | Proactive alerts on, proximity only; confidence `0.6`, possible confidence `0.35`, cooldown `20 s`, closed-door probability `1.0`; obstacle list preserved in template |
| Disabled processing | Internal frame processing, enhancement, mild-blur tolerance, rotation retry; retry interval retained at `5000 ms` |
| Storage/privacy | Session registry, session store and visual memory in memory; purge on camera withdrawal and access-log redaction on |
| Offline/CPU | `HF_HUB_OFFLINE=1`, `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True`, `OMP_NUM_THREADS=1`, `MKL_NUM_THREADS=1` |

`STT_MODEL_SIZE=base` is the existing allowed configuration value; the **local
directory selects Base.en**. Do not substitute the multilingual Base directory.
60 frames/min is an admission limit, not measured completed analysis throughput;
12 FPS is the publisher setting, not detector throughput. In-memory history
is lost on backend restart. Other settings and LiveKit credentials are inherited
from the existing private environment/root `.env` and repository defaults;
credentials and a complete private environment dump are deliberately excluded.

## Restart the existing working installation

Stop the phone session and press Ctrl+C in the current backend terminal. Keep
Docker Desktop and the existing LiveKit service running. From the repository
root in PowerShell, use a new terminal with the existing private configuration:

```powershell
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '0'
$env:VIEWSENSE_DEMO_MILD_BLUR = '0'
$env:VIEWSENSE_DEMO_ROTATION_RETRY = '0'
& $env:ComSpec /d /c 'call "C:\viewsense-models\backend-demo312\start-viewsense-yoloworld.cmd"'
```

This is the reviewed local launcher location, not a portable install path.
If LiveKit was stopped, first run `docker compose -f livekit/docker-compose.yml up -d`
with the already configured private LiveKit files. Reuse the installed Flutter
app and existing backend connection, then create a new session. If the LAN
address changed, follow [the LAN runbook](RUNBOOK-local-demo.md) to update the
private LiveKit/backend address before restarting; do not reuse stale addresses.
The older `demo_stop.ps1` resets voice/provider flags, so rerun this launcher
to restore the checkpoint after using it.

## Reproduce using the sanitized template

The template expects the same existing model directory layout. In PowerShell
from the repository root, replace every angle-bracket placeholder with an
absolute local path/address. Use the already installed Python environment and
models; this procedure does not install or download anything.

```powershell
Copy-Item scripts/start-viewsense-yoloworld.cmd.example scripts/start-viewsense-yoloworld.local.cmd
$env:VIEWSENSE_DEMO_PYTHON = '<absolute-demo-venv>\Scripts\python.exe'
$env:VIEWSENSE_DEMO_MODEL_ROOT = '<absolute-model-root>'
$env:VIEWSENSE_DEMO_DATA_ROOT = '<absolute-data-root>'
$env:VIEWSENSE_DEMO_LIVEKIT_URL = 'ws://<current-laptop-LAN-IP>:7880'
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '0'
$env:VIEWSENSE_DEMO_MILD_BLUR = '0'
$env:VIEWSENSE_DEMO_ROTATION_RETRY = '0'
& $env:ComSpec /d /c 'call scripts\start-viewsense-yoloworld.local.cmd'
```

Model root contains `yolo-world/yolo-world-s.onnx` and
`openclip/open_clip_pytorch_model.bin`. Data root contains
`speech/faster-whisper-base.en` and `ocr/paddlex-cache/official_models/` with the
three OCR directories named above. Both roots may point to the same directory.
Keep matching LiveKit key/secret in the existing gitignored root `.env` or
private process environment; never put them in the template. Keep the local
launcher copy out of commits. The backend reads the root `.env` automatically.

If a Flutter relaunch/build is needed, the existing publisher defaults match
this checkpoint; explicit equivalents are:

```powershell
Set-Location frontend/mobile_flutter
flutter run -d <device> --dart-define=VIEWSENSE_API_BASE_URL=http://<current-laptop-LAN-IP>:8000/api/v1/ --dart-define=VIEWSENSE_STREAM_WIDTH=960 --dart-define=VIEWSENSE_STREAM_HEIGHT=540 --dart-define=VIEWSENSE_STREAM_FPS=12
```

Restart/build commands are documented only; none were executed for this save.

## Reviewed changes and verification limits

Preserved existing changes: PaddleOCR 3.x NumPy text/score handling (explicit
`None` checks preserve empty arrays and zero scores), regression coverage for
wrapped/unwrapped and empty/single/multiple results, real English OCR HTTP
coverage for button/typed/voice routes with fake speech, and the environment
example's corrected `VISION_DETECTOR_MIN_CONFIDENCE` key. No additional
application functionality was changed during checkpoint preparation.

Review consisted of source/configuration inspection and staged-diff hygiene
checks. **No tests, benchmarks, builds or new physical sessions were run.**
Existing tests are committed without claiming a fresh pass. No dependencies
were installed; no merge or push was performed. Historical investigation
reports, `.env`, model weights, recordings, private images, logs and temporary
files are excluded from this checkpoint.
