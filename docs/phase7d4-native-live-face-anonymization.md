# Phase 7D.4 — native Android live face anonymization

> **EXPERIMENTAL — NOT ACCEPTED FOR NORMAL USE.** This checkpoint preserves
> Phase 7D.4 through 7D.4.2B research, not a production-approved implementation.
> Reduced-resolution inference was rejected. The sustained Samsung sample had
> 780/1,587 opaque frames (approximately 49%) and 4.43 protected FPS.
> Live-person coverage and same-process recovery remain unvalidated.
> See `phase7d42b-detector-input-investigation.md` for acceptance blockers.

Branch: `feature/live-face-anonymization`. No commit, push or backend changes.

## Source integration

Installed LiveKit 2.13.2 delegates capture to flutter_webrtc 1.6.3. Its Android
`LocalVideoTrack.ExternalVideoFrameProcessing.onFrame` is invoked on the capture
thread before the WebRTC source sink, encoding, publication and local LiveKit
rendering. Protection is attached by exact native track ID before publication.
The dashboard receives those processed frames; no dashboard overlay is used.

Bundled `com.google.mlkit:face-detection:16.1.7` is the free offline face detector
documented in [Google's Android guide](https://developers.google.com/ml-kit/vision/face-detection/android).
The model is acquired during the build and packaged in the APK, without a runtime
model download or cloud detection API. No model file is added to source control.
The app declares the already installed flutter_webrtc 1.6.3 and its existing
WebRTC Android 150.7871.04 artifact directly for access to native track types;
these are not upgrades. JUnit 4.13.2 is used for host native tests only.

`LiveFaceProcessor` converts each actual I420 camera frame to NV21 for ML Kit,
passing its rotation. All detected faces are mapped back from upright coordinates
to the original buffer and padded by 40% on every side, clamped to the buffer.
Each rectangle is reduced to at most 2x2 constant blocks in both luma and chroma.
Multiple faces are handled independently on every frame. FAST mode and ephemeral
tracking are enabled; landmarks, contours and classification are disabled. No
face identities, tracking IDs, boxes or images cross the platform channel or go
to application storage/logs. Face tracking is not biometric identity matching.

## Fail-closed lifecycle

- Only the exact frame's completed detection can authorize its output. Prior
  detections/boxes are never reused for moving faces. Rotation/scaling use the
  actual current I420 dimensions, not assumptions about preview layout.
- A 180 ms total processing freshness limit, monotonic frame timestamps, conversion
  errors, pending timed-out work, detector errors, invalid geometry and closed
  guards cause a full opaque YUV frame. There is at most one outstanding detector
  task. Its late result is discarded. Input pixels are never returned as fallback.
  Fatal allocation/runtime errors prevent frame delivery rather than return raw
  input. Output preserves the input frame's rotation and timestamp.
- Initialization/attachment failure aborts publication and stops capture. Guards
  are never removed from live native sources: closing a guard makes it opaque.
- SDK `restartTrack` can replace a sender before attaching a processor. The
  protected track subclass prohibits this path and stops capture; recovery must
  create a fresh unpublished, protected track. This deliberately uses the SDK's
  annotated internal constructor and must be reviewed on any future SDK upgrade.
- Transport reconnect/republish retains the guarded source. New-room recovery
  creates a fresh guarded source. Stop/unpublish/background/disposal close capture
  and guard resources. Late token acquisition/attachment cannot reopen a stopped
  camera. Late status responses cannot reactivate a disposed guard.
- English/Arabic status is an accessible live region. It distinguishes recent
  successful processing, shielding, and the unprotected local-only camera preview.
  It always warns that anonymity is not guaranteed. Status polling is informational;
  the native per-frame gate enforces protection independently.

Capture/publish settings remain 960x540, 12 FPS, one layer, 1,500,000 bit/s,
no backup codec. No AI/OCR/STT/Q&A/warning/history/storage/retention/consent API
logic changes are made. Face pixelation necessarily changes the published pixels
also consumed by existing downstream vision; its effect on detection/OCR accuracy
requires physical regression checks.

## Validation and measured performance

- Native host: **9 tests passed**, also through Gradle `:app:testDebugUnitTest`,
  against real geometry, pixel buffers and the
  same fail-closed gate used by the Android processor. Covers all four rotations,
  edge padding, multiple/moving rectangles, stride preservation, stale/reversed
  clocks, duplicate/nonmonotonic timestamps, partial writes, timeouts and closure.
  Host tests do not run Android ML Kit, texture conversion, JNI or actual encoding.
- The acquired ML Kit AAR was verified against Google's official SHA-1
  `aab1bfb4e1be866b82efa1bb7c47210d8ebc836c`.
- Android `:app:testDebugUnitTest :app:assembleDebug` **passed**. The resulting
  debug APK was inspected for bundled model assets and face-detector native
  libraries. Existing Gradle/Kotlin/SDK deprecation warnings remain. This build
  used the Gradle defaults without a backend Dart define; rebuild with the
  configured command below before installing for a real session.
- Flutter: the final camera/localization/publisher/protection/reconnect selection
  passed **91 tests**, including cancellation coverage and English/Arabic
  accessible live-region updates.
- Focused analysis of protection, publishing and their tests passed. Broader
  analysis reports pre-existing Material/Cupertino deprecations and unrelated
  lints. A broader privacy selection found the existing no-logging assertion
  failing in unchanged `lib/diagnostics/warning_diagnostics.dart`; it is not
  changed or silently skipped in this phase.
- Desktop JVM microbenchmark: **0.335 ms/frame** for three 220x220 luma rectangles
  on a synthetic 960x540 direct buffer, 30 warmups and 200 measured iterations.
  This measures masking only; it excludes ML inference, chroma, conversion,
  capture, encoding, transfer and display. It is not phone latency or FPS.
- Native channel exposes only in-memory aggregate frame/opaque counts and mean
  total processing time (`meanProcessingMs`) for future authorized profiling.
- `adb devices` reported no attached device. No APK installation, physical
  face/motion/privacy test or device performance measurement has been performed.

## Limitations

Detection can miss small, rotated, occluded, poorly lit or blurred faces, or
produce false positives. Padding and strong pixelation do not guarantee complete
anonymity. Clothing, surroundings and readable private text remain visible.
Same-frame synchronous detection adds latency and may reduce delivered FPS or
produce opaque periods on a slow device. A 12 FPS configuration is not measured
12 FPS delivery. SDK in-place camera restart intentionally fails closed; use
Stop/Start again to create a new protected track. Arabic copy needs native-speaker
review. Physical multi-face motion, all orientations, background/resume,
reconnection, consent withdrawal and downstream bilingual/vision regressions
remain acceptance work.

## Build and restart (PowerShell)

From the repository root, using the existing documented backend LAN address
(replace it if the backend address has changed):

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\frontend\mobile_flutter'
flutter.bat pub get --offline
flutter.bat gen-l10n
flutter.bat build apk --debug --no-pub --dart-define=VIEWSENSE_API_BASE_URL=http://10.0.0.18:8000/api/v1/
if ($LASTEXITCODE -ne 0) { throw 'Build failed; do not install an older APK' }
$adb = 'D:\dev\Android-SDK\platform-tools\adb.exe'
& $adb install -r .\build\app\outputs\flutter-apk\app-debug.apk
if ($LASTEXITCODE -ne 0) { throw 'Install failed' }
& $adb shell am force-stop com.viewsense.flutterdev
& $adb shell am start -n com.viewsense.flutterdev/.MainActivity
```

Native changes require a full rebuild and reinstall; hot reload is insufficient.
No backend, PostgreSQL, LiveKit or dashboard restart/migration is required.
Choose camera/live-stream consent and start a fresh session on the phone.

Native test/build command from `frontend/mobile_flutter/android`:

```powershell
$env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr'
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug --console=plain
```

## Phase 7D.4.2 — processing and lifecycle correction

Confirmed code defects: I420 plane getters were called for every pixel (WebRTC
creates a ByteBuffer slice per getter), NV21 storage was allocated per frame,
and Tasks.await received a full 180 ms after conversion had already consumed part
of the total 180 ms budget. Synchronized status/close shared the inference lock,
blocking the Android main thread. Previously observed device inference alone
averaged 169.91 ms; 189/446 detections exceeded 180 ms. These explain deadline
shielding; they do not prove the historical permanent-shield failure mechanism.

`Nv21Converter` caches planes/strides and bulk-copies Y rows, preserving V/U order,
padding, and buffer positions. One NV21 input is reused only after its native task
completes. Output I420 buffers remain independently allocated because WebRTC sinks
may retain them. No raw fallback or previous-frame detections are returned.

`DetectorSlot` bounds the entire process to one detector and one reserved input/task
across track/session generations. Timeout does not release or overwrite input.
An explicit direct completion listener discards late results and releases the slot.
Session closure cancels authorization immediately and defers detector retirement
until completion; subsequent sessions can then create a fresh detector. Completed
processing failures also retire it. No new worker threads or unbounded retry queues
are created. An SDK task that NEVER completes cannot safely be cancelled by ML Kit:
the bounded slot stays opaque until an app-process restart. No claim of automatic
recovery from a hung native task is made.

Wait duration now uses the remaining total 180 ms budget. Atomic cancellation and
status counters avoid holding the frame-processing monitor on the main thread.
The timestamp gate is fresh for each track and still rejects nonpositive/reversed
or duplicate timestamps. Aggregate status includes TIMEOUT, STALE_TIMESTAMP,
STALE_FRAME, CONVERSION, PENDING, INITIALIZATION, PROCESSING, CLOSED and CANCELLED,
plus attachmentInitializationErrors, protected/opaque counts, meanProcessingMs and
deliveredFps (native output rate including opaque frames, not remote render FPS).
`LiveFacePrivacy` logs only these aggregate values/state every five seconds of
status polling. Engine-construction failures are INITIALIZATION; asynchronous
ML Kit task failures are PROCESSING. No exception messages or face data are logged.

Offline host validation: 17 native tests and 14 focused Flutter protection/publisher
tests passed. These cover reference conversion with padded direct buffers, byte
ordering, invalid layouts, late completion, exclusive input reuse, repeated
sessions, initialization retry, cancellation, monotonic timestamps, rotations and
fail-closed output. Native tests use a fake engine for lifecycle tests; they do not
claim to run ML Kit/JNI on the JVM. Resolution/FPS/bitrate settings and backend AI
are unchanged; backend person/face evidence integration remains deferred.

Exact offline rebuild from the repository root (existing LAN backend):

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\frontend\mobile_flutter\android'
$env:JAVA_HOME = 'C:\Program Files\Android\Android Studio\jbr'
$env:GRADLE_USER_HOME = 'C:\Users\HP\.gradle'
$privacyDefine = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes('VIEWSENSE_API_BASE_URL=http://10.0.0.18:8000/api/v1/'))
.\gradlew.bat --offline :app:testDebugUnitTest :app:assembleDebug "-Pdart-defines=$privacyDefine" --console=plain
if ($LASTEXITCODE -ne 0) { throw 'Build failed; do not install' }
$adb = 'D:\dev\Android-SDK\platform-tools\adb.exe'
& $adb install -r '..\build\app\outputs\flutter-apk\app-debug.apk'
if ($LASTEXITCODE -ne 0) { throw 'Install failed' }
& $adb shell am force-stop com.viewsense.flutterdev
& $adb shell am start -n com.viewsense.flutterdev/.MainActivity
```

Start a consented live session and inspect `adb logcat -d -s LiveFacePrivacy:I`
alongside WebRTC VideoSendStream statistics. Physical measurements are distinct
from host tests; occasional deadline shielding remains required on slow frames.

### Samsung A32 measurement, 2026-11-29

Final APK built with the offline command above and installed successfully on the
connected SM-A325F. No debugger was attached. The user started a consented live
session, then stopped/started it without restarting the process (PID 32342).
First session: 350 output frames, 270 protected, 80 opaque: 57 TIMEOUT, 13 PENDING,
10 STALE_FRAME. Initial 11–12 encoder FPS occurred with WebRTC's existing automatic
bandwidth adaptation at 360x480; this is not a full-resolution performance claim.
When encoding returned to 720x960, that first session temporarily fell to 4 FPS.

After Stop/Start, counters reset, ML Kit initialization completed, and protected
frames resumed. At 12:13:17.903, second-session aggregates were 356 output frames,
204 protected, 152 opaque (100 TIMEOUT, 51 PENDING, 1 STALE_FRAME), meanProcessingMs
104.3883, deliveredFps 8.3126. All timestamp/conversion/initialization/processing
error counters were zero. The mean includes fast pending rejections, not just
inference. At 12:12:58 and 12:13:09, WebRTC reported 7 and 8 encoder FPS at 720x960,
target 1,500,000 bit/s, no resolution/FPS adaptation. These are sender-side
measurements, not independently measured remote rendering.

Recovery and continued detector completion were observed across these two
sessions; historical permanent shielding was not conclusively reproduced.
Sustained full-size 12 FPS and continuously visible protected video are NOT
achieved: the measured timeout/pending drops still require shielding under the
unchanged 180 ms safety gate. A bounded native lifecycle does not make the A32's
detector faster than its deadline. No resolution, streaming target, model or
backend evidence changes were made to hide this remaining device limitation.

Files changed in this correction: LiveFaceProcessor.java, PrivacyFrameGate.java,
LiveFacePrivacyChannel.java, new Nv21Converter.java and DetectorSlot.java; native
converter/slot/gate tests; this task note. Earlier Phase 7D.4 working-tree edits
remain uncommitted. Final native tests/build passed, 14 focused Flutter tests
passed, and git diff --check found no whitespace errors (existing localization
line-ending warnings only).
