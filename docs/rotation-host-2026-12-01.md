# Whole-window rotation distortion follow-up

Branch: `fix/checklist-round2`. The user clarified that the brief compression
affects **buttons and text as well as the camera image**. Recreating only the
camera renderer did not resolve the reported behavior.

## Final change

- `frontend/mobile_flutter/android/app/src/main/kotlin/com/viewsense/flutterdev/MainActivity.kt`:
  override the Android host's render mode with `RenderMode.texture`.
- `frontend/mobile_flutter/lib/livekit/livekit_publisher.dart`: keep the existing
  video renderer alive instead of replacing it on every orientation change.
- This report. Earlier local changes remain intact.

Flutter documents that its default SurfaceView rendering mode cannot participate
in normal view animation/transforms, while texture rendering supports them.
Texture rendering has a performance cost relative to surface rendering.
[Flutter RenderMode API](https://api.flutter.dev/javadoc/io/flutter/embedding/android/RenderMode.html).
The default opaque activity chooses surface mode unless overridden.
[FlutterActivity source](https://flutter.googlesource.com/mirrors/flutter/+/refs/heads/staging/engine/src/flutter/shell/platform/android/io/flutter/embedding/android/FlutterActivity.java).

Before installing this change, a metadata-only activity dump from the connected
SM A515F confirmed `FlutterSurfaceView=true`, `FlutterTextureView=false`.
The whole-window report and that rendering mode make the Android surface
transition a plausible cause. They do **not** prove the visual cause or fix;
the physical retest remains required.

The final implementation does not change Android's global animation settings,
fullscreen/system-bar policy, orientation availability, camera track or network
connection. The earlier persistent tab-stack key remains responsible for keeping
the session alive across rotation. An animation-only window hint was considered
but omitted because the documented fullscreen restrictions do not match this
app's window configuration.

## Validation

- Full Flutter: `flutter test --no-pub --reporter expanded`: **426 passed**.
  This covers layout/state and the existing reading/voice regressions, not
  Samsung's physical window animation.
- `git diff --check`: passed.
- Offline ARM64 Android build: `gradlew.bat app:assembleDebug --offline --no-daemon`
  with the existing backend URL define and cached dependencies:
  **BUILD SUCCESSFUL**, 2 minutes 37 seconds. The build compiled the native Kotlin
  override against the installed Flutter embedding. Existing Gradle/Kotlin/native
  deprecation warnings remain; no dependency/model/media download occurred.
- `adb install -r` on SM A515F: **Success**, app data preserved. Android reports
  the package update at **2026-12-01 12:47:37**. ViewSense was launched without
  starting the camera.
- After initialization, a metadata-only activity dump confirms
  `FlutterSurfaceView=false`, `FlutterTextureView=true`. No recent Android fatal
  startup exception was found. This verifies activation, not rotation appearance.
- Backend health remains `status:ok`; the backend was not restarted in this phase.
- Backend and dashboard code did not change in this phase; their previously
  passing suites were not repeated. The working backend remains running.

## Retest and limitations

Start a fresh phone session after the update, rotate portrait → landscape →
portrait several times, and inspect the first seconds of **both controls and
camera preview**. Verify there is no restart or new consent prompt. Also compare
scrolling/preview smoothness and check Describe, Read text and warning delivery,
because the texture host adds composition overhead.

No physical success is claimed. No `.env`, credentials, camera media, dependency
or excluded worktree was changed. Changes remain local and uncommitted; nothing
was pushed or merged.
