# ViewSense: multimedia AI assistant

ViewSense is an AI-powered visual assistant for visually impaired people. The phone camera supplies evidence (objects, text); the backend answers questions grounded in that evidence, in English and Arabic, optionally by voice; and a read-only dashboard lets a helper follow a session.

> **Status: development preview.** The API workflow is implemented and covered by automated tests, but **no real AI model, database or LiveKit server has been run yet** (see [Known limitations](#known-limitations)). The system never claims a scene is safe to navigate and never uses face recognition.

| Part | Path | Stack |
|---|---|---|
| Backend API | `backend/` | Python 3.13, FastAPI |
| Mobile app (current) | `frontend/mobile_flutter/` | Flutter 3.47 (Dart 3.13), Android |
| Mobile app (legacy) | `frontend/mobile/` | Expo / React Native (being replaced by Flutter) |
| Dashboard | `frontend/dashboard/` | React 19 + Vite + TypeScript |
| Database migrations | `database/migrations/` | PostgreSQL SQL (not yet applied by the app) |
| Docs and contracts | `docs/` | API and security contracts, design notes, handoffs |

Contributor rules are in [`AGENTS.md`](AGENTS.md). Never commit secrets, camera or audio recordings, private images, or model weights.

## Final local PostgreSQL demo launcher

For the final candidate, use `scripts/start-viewsense-postgres.cmd`. It uses
grounded answers, bilingual OCR, all warning types and 180-second visual-memory
retention. The `.env.example` defaults still leave streaming/frame ingestion off;
this explicitly local demo launcher enables those gates in its child process.
It defaults `VISION_DETECTOR_CLASS_MIN_CONFIDENCE` to
`door:0.2,closed door:0.2,open door:0.25`, preserving a caller's explicit override,
and uses `ALERT_DOOR_MIN_CONFIDENCE=0.2`. Effective class thresholds appear in the
allowlisted startup/dry-run output. Model files remain local.
The door warning gate now uses only box area (default 0.35). Crop-only OpenCLIP
state needs a strict margin (default 0.08); detector state labels are ignored.
A strong CLIP margin (`ALERT_DOOR_STATE_STRONG_MARGIN`, default 0.08) decides
open/closed alone when the pixel vote abstains ("The door looks open"); opposite
or weak votes still answer "can't tell", and "closed" is never given when a dark
gap / opening is visible. The door answer's "a bit blurry" caveat is added only
when the sharpest door frame of the last 5 s is truly blurry (sharpness < 0.008).
Calibration is optional and unset by default; see
[door-state calibration](docs/door-state-calibration.md). `VISION_BLUR_MIN_SHARPNESS`
keeps its 0.08 code default; the stable launcher supplies 0.01 only when the
caller has no override (phone logs: normal scenes median 0.01-0.35, dark/blocked
0.0004-0.0015), and prints the effective value at startup/dry-run.
No SM A515F sharpness statistics were available for calibration; this value follows
the current phone trial and **needs physical test** against unusable frames.
`ALERT_DEBUG=1` also enables session-local numeric `vision_sharpness` min/median/max
and sample counts. Compare ordinary door views with unusable frames before tuning.
Question answering prefers a usable sharper capture from the last two seconds
and retains a blur caveat when using detections. Door-state questions use the most
recent door detection within three seconds and the warning crop classifier result.
See the [door state and UI report](docs/door-state-and-ui-report.md) for current
test evidence and the phone retest checklist.

**Warning policy.** A red banner, the warning sound and vibration are used
only for three hazards: the camera almost touching something
(`camera_blocked`), a wall close ahead, and a closed door (or a door whose
state is unknown) close ahead. They are set by
`ALERT_WARNING_CLASSES=wall,door,closed door,camera_blocked` (code, `.env.example`
and launcher default; values outside this list are ignored). Everything else
(chair, couch, bed, TV, laptop, person, open door, signs, new objects) is spoken
information at most and never vibrates. The app applies the same rule to
alerts from an older backend.

**Very close door/wall and camera blocked.** When the phone almost touches a
door or wall the detector usually loses the box. Two rules cover this:
(1) *large-box memory*: a door/wall box that was large (at least 15 % of the
image) and growing in the last 2.5 s, then vanished while the frame turned
flat or unsharp, gives the door/wall warning once (cooldown applies);
(2) *camera blocked*: flat frames (low thumbnail contrast **and** few edges)
that are also very unsharp (`ALERT_CAMERA_BLOCKED_MAX_SHARPNESS`, default
0.004) and show nothing recognised, for `ALERT_CAMERA_BLOCKED_SECONDS`
(default 0.8, i.e. two frames about a second apart), give "Something very close
to the camera". Darkness alone never counts, so a dim room stays quiet. The
`proactive_alert_frame` debug line records texture, sharpness, the blocked timer,
the memory decision and each candidate's source. Thresholds **need a phone test**.

**Signs are never walls.** A sign keyword (EXIT, خروج, ...) read in the frame,
or in the last 4 s, suppresses the wall candidate; a wall seen before OCR has
read that frame waits for OCR (at most 4 s, so a real wall is never silenced for
long). While a wall-like box or a recent sign is in view, the LiveKit sampler
reads text on every analysed frame (about 1 s) instead of every
`LIVEKIT_OCR_INTERVAL_MS`. Signs are spoken information, never a red warning.
The `wall_gate` field of `proactive_alert_frame` shows the decision.
Older status/test counts elsewhere in this README describe earlier checkpoints;
see [final review](docs/final-review-report.md) for fresh results and limitations.

1. Run `ipconfig` and find the laptop's active Wi-Fi IPv4 address. Keep the phone
   and laptop on the same network. Put private `DATABASE_URL`, `LIVEKIT_API_KEY`
   and `LIVEKIT_API_SECRET` values in your untracked root `.env`, matching the
   local PostgreSQL/LiveKit services. Image persistence additionally needs
   `PRIVATE_IMAGE_STORAGE_ENABLED=true` and explicit in-app image consent.
2. Place already-installed models outside Git, for example:

   ```text
   C:\viewsense-models\yolo-world\yolo-world-s.onnx
   C:\viewsense-models\openclip\open_clip_pytorch_model.bin
   C:\viewsense-models\ocr\paddlex-cache\official_models\PP-OCRv5_mobile_det\
   C:\viewsense-models\ocr\paddlex-cache\official_models\en_PP-OCRv5_mobile_rec\
   C:\viewsense-models\ocr\paddlex-cache\official_models\arabic_PP-OCRv5_mobile_rec\
   C:\viewsense-models\ocr\paddlex-cache\official_models\PP-LCNet_x1_0_textline_ori\
   C:\viewsense-models\speech\faster-whisper-tiny\
   ```

   No model download is performed. `VIEWSENSE_DEMO_DATA_ROOT` can point to a
   separate OCR/speech root. Individual standard model path variables can also
   override the derived paths. The launcher reports missing paths before launch.
3. Start PostgreSQL with the existing image/configuration:
   `docker compose -f database/docker-compose.yml up -d --pull never`.
   See [database setup](database/README.md) if its local configuration is missing.
   From `backend`, load the private database URL without displaying it, then
   apply migrations **0001–0009** in order:

   ```powershell
   # Use your existing Python environment with psycopg and the model runtimes.
   $demoPython = '.\.venv\Scripts\python.exe'
   @'
   import os
   from dotenv import dotenv_values
   from app.db.migrate import main
   url = dotenv_values('../.env').get('DATABASE_URL')
   if not url:
       raise SystemExit('Set DATABASE_URL in the private root .env first')
   os.environ['DATABASE_URL'] = url
   raise SystemExit(main(['--apply']))
   '@ | & $demoPython -
   ```

4. Start LiveKit using the existing private compose configuration:
   `docker compose -f livekit/docker-compose.yml up -d --pull never`.
   On another laptop, prepare the LAN config as described in
   [LiveKit setup](livekit/README.md); use the same LAN address and credentials
   for backend and server. No `.env` preparation commands were executed by the
   final review.
5. From the repository root, set launcher inputs in PowerShell. The `.cmd` reads
   the **calling shell**, not dotenv, for these inputs; backend settings still
   read private `.env` normally:

   ```powershell
   $env:VIEWSENSE_DEMO_LAN_IP = '<laptop-wifi-ip>'
   $env:VIEWSENSE_DEMO_MODEL_ROOT = 'C:\viewsense-models'
   # Optional separate OCR/speech root:
   # $env:VIEWSENSE_DEMO_DATA_ROOT = 'D:\viewsense-models'
   $env:VIEWSENSE_DEMO_PYTHON = "$PWD\backend\.venv\Scripts\python.exe"
   $env:VLM_PROVIDER = 'grounded'
   # Optional CPU comparison; default is 4 ONNX vision threads:
   # $env:VISION_THREADS = '1'
   # Bonus 2 segment: set to 1, then restart backend; 0 for main demo:
   $env:VIEWSENSE_DEMO_ENHANCEMENT = '0'
   .\scripts\start-viewsense-postgres.cmd
   ```

   `VIEWSENSE_DEMO_CHECK_ONLY=1` validates model paths/settings without starting
   a server. Unset it (or set to `0`) before actually starting the demo.
   The bounded frame queue, single in-flight frame, one-second sampling, five-second
   OCR cadence and heavy-inference gate remain enabled. Enhancement provenance
   appears as `enhanced: ...` in the dashboard for frames where it is applied;
   the original preview is retained. See [measurements](docs/final-review-report.md)
   before choosing enhancement for the main demonstration.
6. In separate terminals:

   ```powershell
   cd frontend/dashboard
   npm run dev -- --host 0.0.0.0
   ```

   ```powershell
   cd frontend/mobile_flutter
   flutter run --dart-define=VIEWSENSE_API_BASE_URL=http://<IP>:8000/api/v1/
   ```

   Use the laptop LAN address for dashboard pairing/API selection as well.
   Complete the [EN/AR phone checklist](docs/final-demo-checklist.md). The
   [answer-mode explanation](docs/answer-mode.md) distinguishes AI-derived
   evidence from optional SmolVLM generation.

---

## 1. Required software

| Tool | Version used | Needed for |
|---|---|---|
| Git | any recent | everything |
| Python | **3.13** | backend |
| Node.js / npm | **22.12+** / 10+ (tested: 22.19 / 10.9) | dashboard (and the legacy Expo app) |
| Flutter SDK | **3.47** stable (Dart 3.13) | mobile app |
| Android SDK + platform tools (`adb`), JDK 17 | via Android Studio | building and installing the APK |
| An Android phone (tested: Samsung Galaxy A51) | Android 10+ | device testing (optional) |

Optional and **not installed by default** (each needs team approval; see §7): onnxruntime + YOLO model, PaddleOCR, faster-whisper, Piper, PostgreSQL, a LiveKit server (Docker), and a local LLM server (e.g. Ollama).

---

## 2. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate                # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt       # FastAPI, pydantic-settings, livekit-api, Pillow, numpy, pytest, httpx
copy ..\.env.example ..\.env          # macOS/Linux: cp ../.env.example ../.env
```

Run (local machine only):

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers
```

To test with a phone on the same Wi-Fi, bind to the LAN and allow the port through your firewall **for the private network only**:

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers
```

- Health: <http://127.0.0.1:8000/api/v1/health>
- What is actually available: <http://127.0.0.1:8000/api/v1/capabilities>
- OpenAPI docs: <http://127.0.0.1:8000/docs>

Tests:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest -q
```

Expected: **all pass, about 35 skipped**. Skipped tests need PostgreSQL, a LiveKit server or real model files; skipped tests are not passes. Details, migrations and LiveKit notes: [`backend/README.md`](backend/README.md).

---

## 3. Mobile app (Flutter)

```powershell
cd frontend/mobile_flutter
flutter pub get            # also generates lib/l10n/app_localizations*.dart
flutter analyze
flutter test
```

Build a debug APK that talks to your development backend. Use your PC's LAN address; it is never hard-coded:

```powershell
flutter build apk --debug --dart-define=VIEWSENSE_API_BASE_URL=http://<your-pc-lan-ip>:8000/api/v1/
adb devices                                   # find <DEVICE_SERIAL>
adb -s <DEVICE_SERIAL> install -r build/app/outputs/flutter-apk/app-debug.apk
```

`android/local.properties`, the Gradle wrapper jar and scripts, and `GeneratedPluginRegistrant.java` are generated locally by Flutter and are not committed. More details: [`frontend/mobile_flutter/README.md`](frontend/mobile_flutter/README.md).

---

## 4. Dashboard

```powershell
cd frontend/dashboard
npm install
copy .env.example .env.local      # sets VITE_API_BASE_URL (public config only, never secrets)
npm run dev                       # http://localhost:5173
npm run build                     # type-check + production build
```

To view a session, the phone user creates a **viewer credential**. You paste the backend address, session ID and that credential into the dashboard. The credential stays in the tab's memory only. Add the dashboard origin to `CORS_ORIGINS` in `.env` if it is not `http://localhost:5173`. More: [`frontend/dashboard/README.md`](frontend/dashboard/README.md).

For the Windows laptop + Android live demo, follow [`docs/RUNBOOK-local-demo.md`](docs/RUNBOOK-local-demo.md).

---

## 5. Environment configuration

All backend settings live in the repository-root `.env`; copy `.env.example`, which documents every variable. `.env` is git-ignored. **The defaults are the safe ones:**

| Setting | Default | Meaning |
|---|---|---|
| `SESSION_AUTH_MODE` | `enforced` | Every session route needs a bearer credential |
| `MEDIA_STREAMING_ENABLED` | `false` | No LiveKit tokens (live media off) |
| `FRAME_INGESTION_ENABLED` | `false` | Frame-upload route not mounted (dev/test only when on) |
| `VOICE_QUESTIONS_ENABLED` | `false` | Voice route not mounted (dev/test only when on) |
| `VLM_PROVIDER` | `mock` | `grounded` gives deterministic evidence-only answers (en/ar); `local_llm` needs a local server |
| `VISION_DETECTOR` / `VISION_OCR` | `none` | Set to `yolo_onnx` / `paddleocr` with **absolute local model paths** |
| `STT_PROVIDER` / `TTS_PROVIDER` | `none` | `faster_whisper` / `piper` with local model paths |
| `ACCESS_LOG_REDACTION` | `true` | Session IDs and credentials are redacted from logs |
| `CORS_ORIGINS` | localhost dev origins | `*` is refused outside development |

Secrets (`LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`) go only in your local `.env`. Never put them in `.env.example`, code, docs or `VITE_`/`EXPO_PUBLIC_` variables.

---

## 6. What is implemented

| Capability | State |
|---|---|
| Sessions, explicit per-media consent, owner/viewer credentials, expiry, rate limits | Implemented and tested |
| Flutter: consent screens, local camera preview, lifecycle cleanup, English/Arabic + RTL, backend capability check | Implemented and tested; camera verified on a Samsung A51 (older builds) |
| Image validation and decoding (EXIF orientation, size and bomb limits, quality: dark/blurry) | Implemented and tested on real images |
| Vision pipeline with provenance, timeouts and cancellation; YOLO (ONNX) and PaddleOCR adapters | Implemented; **models not installed** |
| Flag-gated, owner-only frame upload (`docs/frame-ingestion-contract.md`) | Implemented (dev only) |
| Grounded Q&A in English and Arabic (scene, read text, find/count objects, changes, history, time windows, quality-aware, never invents objects, no safety claims) | Implemented and tested |
| Visual memory with full-session search (`GET /sessions/{id}/observations`) | In-memory implemented; PostgreSQL SQL written, not run |
| Voice questions (speech to text, answer, text to speech) with microphone consent | Implemented behind a flag; **no speech models**; the app has **no microphone permission** |
| LiveKit token and room lifecycle (server side) | Implemented; **no server tested**; streaming off |
| Dashboard: session status, evidence timeline, Q&A with uncertainty, capabilities | Implemented; browser and screen-reader checks pending |
| Log redaction; no tracebacks to clients | Implemented and tested |

API additions: [`docs/api-additions-2026-11.md`](docs/api-additions-2026-11.md). Base contract: [`docs/api-contract.md`](docs/api-contract.md). Auth: [`docs/session-auth-contract.md`](docs/session-auth-contract.md). Latest status: [`docs/overnight-development-handoff.md`](docs/overnight-development-handoff.md).

---

## 7. AI models and infrastructure (not included; approval needed)

| Component | Needs | Guide |
|---|---|---|
| Object detection | `onnxruntime` (~15 MB) + YOLO11n/YOLOv8n `.onnx` (~11 MB, **AGPL-3.0**) | [`docs/vision-model-setup.md`](docs/vision-model-setup.md) |
| OCR | `paddlepaddle` + `paddleocr` (large, 100+ MB) + model folders; Arabic needs evaluation | same |
| Speech to text | `faster-whisper` + local model folder | `.env.example` (`STT_*`) |
| Text to speech | Piper executable + `.onnx` voice and `.onnx.json` config per language | `.env.example` (`PIPER_*`) |
| Answers from an LLM | Local OpenAI-compatible server on loopback/LAN (`LOCAL_LLM_URL`, `LOCAL_LLM_MODEL`) | `docs/vlm-adapter-design.md` |
| Database | PostgreSQL (+ pgvector later); migrations `0001`–`0004` | `docs/session-persistence-retention-plan.md` |
| Live media | Self-hosted LiveKit server | `docs/livekit-real-server-test-plan.md` |

Keep all model files **outside the repository** (e.g. `C:\viewsense-models\`). Nothing is ever downloaded automatically; a configured but missing model file stops the backend at startup with a clear error.

---

## Known limitations

- No real AI inference has run yet; without models, frames are reported as "not analysed" (never as "nothing there").
- In-memory storage only: sessions and evidence are lost on restart; run a single uvicorn worker.
- Arabic answer wording and object names are drafts pending native-speaker review.
- The phone never uploads frames or records audio yet (no sender, no microphone permission).
- Release builds are not configured (debug only; cleartext HTTP to the LAN backend in debug builds).
- The official 74-task roadmap document is not in this repository.
