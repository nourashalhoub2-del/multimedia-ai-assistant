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
