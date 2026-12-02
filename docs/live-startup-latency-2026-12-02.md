# Startup warm-up, live detection and Samsung verification

Branch: `feat/dashboard-redesign`, as explicitly authorized. Dashboard redesign
and helper-message delivery/acknowledgements are preserved. No new dependencies,
downloads, real `.env` edits, commits, pushes or merges.

## Changes

- `backend/app/main.py`, `services/vision/factory.py`, `warmup.py`, `adapters.py`:
  perform actual inference before lifespan yields and Uvicorn prints Application
  startup complete. Generated in-memory text exercises YOLO, primary English
  OCR, Arabic recognition even with zero detected text boxes, and both OpenCLIP
  image/text encoders. Log model construction, per-stage inference and total time.
  Dummy data never enters a session, memory, alerts or image storage.
- `services/vision/pipeline.py`, `ingestion.py`: use the existing bounded preview
  mailbox for fresh CPU ONNX detections. One dedicated executor and a detector
  mutex prevent concurrent detector calls. Live boxes publish to the same cache
  and warning path immediately, independently of retained-frame OCR/embedding.
  The retained-frame pipeline still produces OCR, embeddings and history.
- `services/vision/ocr_process.py`: move live PaddleOCR to one persistent child
  using standard-library multiprocessing. A native OCR call cannot hold the
  RTC/API process's interpreter. At most one capture may be outstanding; no
  unbounded child queue. A timed-out reply is discarded before a new capture is
  sent, never attached to different pixels. Shutdown terminates the child.
- `backend/app/config.py`: configurable `VISION_OCR_FRAME_TIMEOUT_SECONDS`,
  default **2.5 seconds**. Ordinary frame OCR is skipped on deadline. Explicit
  Read text retains its existing separate budget; a failed/timed-out refresh
  reports pending/unavailable rather than persisting an empty successful read.
  Deadline-expired parent inference waiting for the model gate cannot later
  start stale work. Door crop scoring declines a busy gate rather than delaying
  live warnings; uncertainty remains honest.
- `frontend/mobile_flutter/lib/livekit/livekit_publisher.dart`: log token,
  LiveKit connect, camera initialization/publication, microphone initialization/
  publication and publisher-ready times; initialize consented camera and mic
  concurrently. SDK track publication still uses its own serialization.
- `screens/camera_screen.dart`: log session creation/ready, first observation and
  first boxes, including capture age. Start retries capabilities after a cold
  backend failure; older failed requests cannot overwrite a recovered result.
  Duplicate Start requests are guarded while retry/consent is pending.
- `services/livekit/rtc_video_track.py`: log the first received RTC frame time.
- `screens/settings_screen.dart`: Voice is directly below Language, expanded by
  default. Automatic and Test voice are shown without needing an installed voice
  list. Device voice enumeration waits for interaction, so the hidden Settings
  tab does not initialize TTS during app startup.

## Before and after evidence

Before values were supplied from the user's phone/capabilities measurements:
session start about **10 s**, boxes about **20 s**, OCR max **27,008 ms**, embedding
max **6,042 ms**, detector mean **215 ms**.

An instrumented Samsung run after startup warm-up/live detection recorded:

| Step | Measured time |
|---|---:|
| LiveKit connect | 1,482 ms |
| Camera initialization + publication | 1,445 ms |
| Microphone initialization + publication (overlapped) | 1,693 ms |
| Publisher ready | 3,451 ms |
| Session ready, including creation | 3,804 ms |
| First observation, two detections | 4,884 ms |
| First boxes callback | 4,885 ms |
| Age of that box evidence | 666 ms |
| Backend first RTC frame after subscription | 656 ms |

These are logged callbacks, not a claim about recognition accuracy or subjective
voice quality. This measurement preceded the final capability-retry/OCR-child
deployment, which is revalidated below. Final timing results pending.

The quiet first warm-up run before OCR process isolation took **26,273 ms**
total, including model construction **13,381 ms**, YOLO **280 ms**, EN recognition
**1,223 ms**, AR recognition **342 ms**, OpenCLIP image **10,916 ms**, and text
**118 ms**. This cost occurs before readiness, not after the phone taps Start.
Warm-up numbers vary with disk cache and competing build/test workload.

## Validation and deployment

- Focused live-box/deadline/worker tests: **50 passed**.
- Focused Samsung startup recovery/Voice tests: **59 passed**.
- Full backend/Flutter suites and final APK installation: results pending.
- Dashboard: **184 passed, 24 files**.
- No source changes to dashboard, helper delivery/ACK schema or real `.env`.
- Earlier APK URL verification matched exactly
  `http://192.168.10.169:8000/api/v1/`; final artifact/hash verification pending.
- On-device accessibility inspection directly found Voice, Test voice and
  Automatic below Language. Final APK retains that layout.

## Phone retest

1. Wait for Application startup complete, then open ViewSense. Settings should
   show Voice below Language with Test voice and Automatic already expanded.
2. Aim steadily at a well-lit object before Start; enable camera/live streaming
   in the consent sheet (microphone too if testing Ask). Measure Start to first
   boxes; use the session_start logs to separate capture/network/analysis work.
3. While boxes update, Read text in English and Arabic. Slow background OCR must
   not freeze boxes; a busy reading may say it is pending. Repeated speech in the
   same language must keep the selected voice.
4. Check Describe, warnings, helper-message card/speech/ACK and dashboard history.
   Restart the backend once with the app open, wait for warm-up, then retry Start
   to confirm a failed startup capability check does not persist.
