# Live vision phone test (Windows + Android)

This is the opt-in checklist for sending sampled LiveKit frames through YOLO11n ONNX,
PaddleOCR, and OpenCLIP and displaying derived results on the dashboard. Use only
approved model files already present outside the repository. Do not download or copy
weights into this repository.

## What the live path does

1. A publisher token starts the backend `LiveKitRtcCoordinator`. It joins the session's
   LiveKit room and `RtcVideoTrackSource` converts subscribed video frames to in-memory JPEGs.
2. `LiveKitFrameSampler` checks room, publisher identity, active session, and camera/live-stream
   consent. It accepts at most one frame per second and drops a frame if that session is busy.
3. `FrameIngestWorker` hands the bounded job to `FrameIngestionService`. Detection and OpenCLIP
   run on every accepted frame; PaddleOCR runs on the first frame and then at its configured,
   slower cadence. All three model calls use the shared `inference_gate` lock.
4. `VisionRuntime` selects the real local providers. Derived `FrameEvidence` is stored per
   session in the configured session store and visual memory; raw frames are not persisted.
5. The dashboard reads `/frames` and `/sessions/<id>/observations`. Its Evidence timeline shows
   object labels, recognised text, and provider provenance. Viewer credentials remain scoped
   to one session.

Production code already contained the RTC subscription, real provider adapters, ingestion,
storage/search, and dashboard rendering. Tests use fakes only. The missing live controls were
the one-frame-per-second ceiling, drop-on-busy recovery, and reduced OCR cadence; those are now
part of the sampler. Live vision remains off by default.

## Run the test

1. Complete the ordinary LAN setup in [RUNBOOK-local-demo.md](RUNBOOK-local-demo.md) through
   the phone health check. From the repository root, synchronize LiveKit first:

   ```powershell
   python scripts/sync_backend_livekit_env.py --streaming on
   ```

   This command sets streaming and room control, but deliberately resets frame ingestion and
   sampling to `false`.

2. Edit only your local, gitignored root `.env` after running the sync command. Use paths to
   approved models already on this laptop:

   ```dotenv
   # Or use scripts\demo_start.ps1 -Vision, which performs the streaming sync
   # first and then changes only these two non-secret keys in the local root .env.
   FRAME_INGEST_WORKER_ENABLED=true
   FRAME_INGEST_QUEUE_MAX=1
   FRAME_MAX_CONCURRENT=1
   FRAME_MIN_INTERVAL_MS=1000
   LIVEKIT_SAMPLE_INTERVAL_MS=1000
   LIVEKIT_SAMPLE_QUEUE_MAX=1
   LIVEKIT_OCR_INTERVAL_MS=5000

   VISION_DETECTOR=yolo_onnx
   VISION_DETECTOR_MODEL_PATH=C:\viewsense-models\yolo11n.onnx
   VISION_DETECTOR_MIN_CONFIDENCE=0.5
   VISION_DEVICE=cpu
   VISION_THREADS=1

   VISION_OCR=paddleocr
   VISION_OCR_LANGUAGE=en
   VISION_OCR_DET_MODEL_DIR=C:\viewsense-models\ocr\det
   VISION_OCR_REC_MODEL_DIR=C:\viewsense-models\ocr\rec
   VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR=C:\viewsense-models\ocr\textline_ori
   VISION_OCR_ENABLE_MKLDNN=false

   EMBEDDING_PROVIDER=openclip
   EMBEDDING_MODEL_PATH=C:\viewsense-models\openclip\ViT-B-32.pt
   EMBEDDING_DEVICE=cpu
   OPENCLIP_MODEL_ARCH=ViT-B-32
   EMBEDDING_DIMENSIONS=512
   ```

   For Arabic only, set `VISION_OCR_LANGUAGE=ar` and point
   `VISION_OCR_REC_MODEL_DIR` at the approved Arabic recognizer. For bilingual
   English/Arabic, retain the English primary model and set the local-only
   `VISION_OCR_SECONDARY_REC_MODEL_DIR` to the existing Arabic recognizer.
   PaddleOCR 3.x shares one detector/orientation pass and recognizes the same
   crops with both models; uncertain Arabic crops get a recognition-only
   orientation retry. Restart after changing local configuration. Keep the
   5-second OCR cadence and measure CPU latency before phone testing. See
   [bilingual validation and limitations](results/bilingual-ocr-2026-11-22.md).

### Optional voice questions with local models

After `sync_backend_livekit_env.py --streaming on`, add these values only to the
local, gitignored root `.env`. Reuse model directories already present on the
laptop; do not download models for the live test.

```dotenv
VOICE_QUESTIONS_ENABLED=true
STT_PROVIDER=faster_whisper
STT_MODEL_DIR=<absolute path to the existing faster-whisper model directory>
STT_MODEL_SIZE=tiny
STT_DEVICE=cpu
STT_COMPUTE_TYPE=int8
STT_TIMEOUT_SECONDS=30

VLM_PROVIDER=local_smol
SMOL_VLM_MODEL_PATH=C:\viewsense-models\smolvlm-256m-instruct
SMOL_VLM_MAX_NEW_TOKENS=96
VLM_TIMEOUT_SECONDS=30
```

Confirm both model directories exist before starting the backend. The Flutter
voice panel reports separate configuration errors when speech recognition is
not ready, the voice route is disabled, or the answer provider is not
`local_smol`. These settings are local test settings only; do not commit `.env`.

3. Start the backend, dashboard, and Flutter app exactly as in the local demo runbook. Do not
   start the phone session until backend startup succeeds; a missing model path fails startup.

4. On the phone select **Camera**, approve the requested camera and live-stream consent, start
   the stream, then select **Share with dashboard**. Keep the phone screen on and stay in the app.

5. Read the Session ID and viewer credential with the adb snippet in the local demo runbook.
   Paste them into `http://localhost:5173` and select **Connect**. Enable **Auto-refresh every
   5 s**, or select **Refresh** manually.

6. Present an ordinary object, then an English or Arabic printed sign matching the configured
   OCR language. Confirm the Evidence timeline receives new observations and names the real
   providers in provenance. An OCR observation may take up to the configured five-second cadence.
   This is a functional smoke test, not a model-accuracy assessment or mobility guidance.

## Turn everything off

7. End the phone session, disconnect the dashboard, stop the app/backend/dashboard terminals,
   then restore the local streaming gates:

   ```powershell
   cd <repo-root>
   python scripts/sync_backend_livekit_env.py --streaming off
   ```

   The sync command writes `MEDIA_STREAMING_ENABLED=false`, `FRAME_INGESTION_ENABLED=false`,
   and `LIVEKIT_FRAME_SAMPLER_ENABLED=false`. Leave all three off after the test.
   If voice was enabled for the test, also restore the local `.env` values to
   `VOICE_QUESTIONS_ENABLED=false`, `STT_PROVIDER=none`, and `VLM_PROVIDER=mock`
   before the next backend start. The sync script intentionally changes only
   streaming-related values.

### Optional automatic warnings

Automatic warnings remain disabled in committed configuration. For a local
test only, add the following to the gitignored root `.env` after the live
vision settings above are working:

```dotenv
PROACTIVE_ALERTS_ENABLED=true
ALERT_COOLDOWN_SECONDS=20
ALERT_CLOSED_DOOR_MIN_PROBABILITY=0.32
ALERT_CLOSED_DOOR_MIN_MARGIN=-0.02
```

The door check compares the existing OpenCLIP image embedding with fixed
closed-door, open-door, doorway, wall and hallway prompts. It uses CLIP's
standard logit scale of 100. The default probability and margin were calibrated
from the 2026-11-21 phone-test pair; keep local calibration frames gitignored.
OCR warnings
announce only configured sign keywords whose OCR text is at least three
characters and confidence is at least 0.6. Object announcements use only the
configured obstacle-class list at confidence 0.6 or higher. Generic text,
other objects and scene changes remain information-only dashboard events.
Override the comma-separated lists with `ALERT_SIGN_KEYWORDS` and
`ALERT_OBSTACLE_CLASSES`.

To inspect prompt scores without committing images, point the local scoring
script at a folder outside the repository and an approved checkpoint already
on disk:

```powershell
cd backend
python scripts/score_door_prompts.py C:\local-test-images C:\viewsense-models\openclip\ViT-B-32.pt
```

The script prints file names and numeric scores only. It does not copy or
store the images.
