# Rotation, Describe latency and delayed boxes

Branch: `fix/checklist-round2`. Continues the local backend/media corrections in
`start-delay-2026-12-01.md`. No physical success is claimed for this update.

## Confirmed causes and corrections

| Symptom | Cause | Correction |
|---|---|---|
| Rotation returns to Start | The portrait and landscape shells mount their IndexedStack under different parent trees. Flutter disposes the camera state during that switch. | Give the entire tab stack a persistent GlobalKey so the active/starting camera and owner session survive reparenting. |
| Describe speaks much later than the object answer | It awaited three endpoints together, including explicit Read text, which can start a new OCR inference. Runtime object-answer samples were 258–1,960 ms including one speech request, while OCR had reached roughly 30 seconds. | Describe obtains already available OCR through current observations. Optional text/colour enrichment has a 500 ms budget; the question has a six-second budget. Explicit Read text remains unchanged. |
| No-camera reply despite visible boxes | A question can return no evidence while the independently polled overlay holds a fresh detection; previously that negative sentence was always included in Describe. Rotation also ended the session. | Production Describe accepts a question answer only when it cites evidence. When unavailable, it can use the latest displayed detection, provided its original capture remains within three seconds. No generic absence sentence is combined with that fresh object summary. |
| Boxes visibly lag or linger | The app polled every two seconds and could display an observation for 15 seconds. | Poll once per second; expire overlay boxes and automatic announcements after three seconds measured from capture time. Backend history/evidence retention is unchanged. |
| Speech may wait on the network | Automatic voice ranking favoured network voices. | Keep the quality ranking for the voice picker, but automatic playback prefers an available local voice. Explicit user selections are honoured, including online voices. |

Describe fallbacks report object names only. They use the existing label
translations and use generic `door` wording for detector labels `closed door`
and `open door`; detector wording is not proof of door state. An expired box is
never reused. Automatic object speech is suppressed while Describe is working.

The optional request timeout stops waiting for that result; it does not cancel
an HTTP request already in flight. Describe's optional endpoints perform reads
and colour analysis, rather than triggering a new OCR model run. Six seconds is
a response budget, not a promised speech-start time: device TTS initialization,
an explicitly selected online voice and transport conditions can still add delay.

## Files

- `frontend/mobile_flutter/lib/navigation/app_shell.dart`
- `frontend/mobile_flutter/lib/api/live_detections.dart`
- `frontend/mobile_flutter/lib/screens/camera_screen.dart`
- `frontend/mobile_flutter/lib/session/scene_description.dart`
- `frontend/mobile_flutter/lib/speech/voice_selection.dart`
- `frontend/mobile_flutter/lib/speech/answer_playback.dart`
- `frontend/mobile_flutter/test/rotation_description_latency_test.dart`
- `frontend/mobile_flutter/test/camera_b3_findings_test.dart`
- `frontend/mobile_flutter/test/live_detections_test.dart`
- `frontend/mobile_flutter/test/round2_voice_test.dart`
- This report.

The four backend changes from the previous investigation are retained locally;
no additional backend implementation changed in this phase. The ignored LiveKit
media configuration still advertises the verified laptop address 192.168.1.105.
No `.env`, model, media or credential was changed or staged. No dependency was
installed and no download is required. No commit, push or merge was performed.

## Validation

- Focused rotation/Describe/UI/voice set: **32 passed**.
- Camera integration widget tests after adopting the fresh-box fallback:
  **42 passed**. Includes a separate failure case with no available observation.
- Full Flutter: `flutter test --no-pub --reporter expanded`: **419 passed**,
  zero failures. After the final generic-door wording addition, all **9** tests
  in `rotation_description_latency_test.dart` passed, including two new door-label
  cases. Focused counts overlap and must not be added to the full count.
- `flutter analyze --no-pub`: zero errors/warnings; **47 informational installed-SDK
  deprecation notices**, exit 1 because infos are fatal by default.
- Dashboard: `npm test -- --run`: **141 passed in 21 files**.
- The unchanged backend code passed **2,743 tests, 201 skipped** during the
  immediately preceding backend investigation; it was not rerun for Dart changes.
- `git diff --check`: passed.
- Offline ARM64 APK: `android/gradlew.bat app:assembleDebug --offline --no-daemon`
  with `-Ptarget-platform=android-arm64`, `-Ptarget=lib/main.dart`,
  `-Pbase-application-name=android.app.Application`, `-Ptrack-widget-creation=true`
  and the base64 encoded Dart define
  `VIEWSENSE_API_BASE_URL=http://192.168.1.105:8000/api/v1/`: **BUILD SUCCESSFUL**,
  1 minute 58 seconds. Existing Gradle/Kotlin/native deprecation warnings remain.
  No dependency download was permitted by the build's offline mode.
- Updated `build/app/outputs/flutter-apk/app-debug.apk` (203,561,001 bytes) was
  installed on the connected SM A515F using `adb -s RZ8N501MYRY install -r`:
  **Success**. App data was preserved; nothing was uninstalled or cleared.
  Installation does not establish physical behavior or speech latency.
- The backend at `http://192.168.1.105:8000/api/v1/health` still returns `status:ok`.

## SM A515F retest — still required

1. Open the updated app, choose automatic voice in Settings if a previously
   selected online voice is still slow, then return to Assist.
2. Start once, wait for the picture, rotate portrait → landscape → portrait.
   The session should remain active; there should be no new consent sheet or
   Start screen. Repeat while startup is still in progress.
3. With a current box present, tap Describe once. Record time to the answer card
   and time to the first spoken word separately. Optional OCR/colour delay must
   not force a new OCR run before the object answer is shown.
4. Change the scene. Observe new boxes and ensure old boxes disappear within
   three seconds if no fresh result replaces them. A three-second disappearance
   is not proof that the scene contains no objects.
5. Repeat with a door detection. An overlay-based fallback must say only `door`,
   without deciding its state from the detector label. Check explicit Read text,
   Ask, EN/AR, warning vibration/speech and Stop independently.

Cold model inference and changing camera scenes can still delay new detections.
These changes remove identified resets/waits and stale display behavior; actual
latency and recognition on the phone remain to be measured.
