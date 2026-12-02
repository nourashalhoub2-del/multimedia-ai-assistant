# Remote / physical Android device readiness (Wave 9)

## APK build readiness — **CONFIGURATION READY, DEVICE NOT VERIFIED**

| Check | Status |
|-------|--------|
| Flutter SDK on audit machine | **NOT INSTALLED** (`flutter` not on PATH) |
| `flutter test` / `flutter build apk` | **NOT RUN** locally |
| GitHub Actions `flutter-regression.yml` | Configured; **NOT VERIFIED** (`gh` not authenticated) |
| Application ID | `com.viewsense.flutterdev` |
| Permissions | `CAMERA`, `RECORD_AUDIO` (consent-gated) |

## Reproducible debug APK (team workstation with Flutter 3.24.x)

```powershell
cd frontend\mobile_flutter
flutter pub get
flutter gen-l10n
flutter analyze
flutter test
flutter build apk --debug `
  --dart-define=VIEWSENSE_API_BASE_URL=http://<LAPTOP_LAN_IP>:8000/api/v1/
```

Install:

```powershell
adb install -r build\app\outputs\flutter-apk\app-debug.apk
```

## Backend / LiveKit (same LAN)

| Variable | Example |
|----------|---------|
| `LIVEKIT_URL` | `ws://192.168.x.x:7880` (not `127.0.0.1` on phone) |
| `VIEWSENSE_API_BASE_URL` (dart-define) | `http://192.168.x.x:8000/api/v1/` |
| `MEDIA_STREAMING_ENABLED` | `true` |

Preflight: `python scripts/livekit_preflight.py ws://<LAN_IP>:7880 --phone-test`

## When a physical Android device is required

The codebase is **test-ready** with fake transports and CI workflow. A **physical phone** is required to verify:

- Real camera preview + LiveKit publish on LAN (**Tasks 14, 29, T17**)
- Operator `publishData` → mobile inbox (**51/52**)
- Voice STT/TTS round-trip (**35**)

**Do not** claim those paths verified until that device session is run and logged.

## Task 62 UI on device

- Connection banner on History (API pending count + LiveKit phase).
- Honest copy: queued questions are **not delivered**; live stream **not connected** after pause/stop.