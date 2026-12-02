# Mobile app

ViewSense-branded Expo TypeScript mobile client for the Multimedia AI
Assistant. The current screen checks `GET /api/v1/health` and reports loading,
connected, or unavailable state.

## Configure the backend

Copy `.env.example` to `.env.local`, then set `EXPO_PUBLIC_API_BASE_URL`.

- Android emulator: `http://10.0.2.2:8000`
- iOS simulator: `http://127.0.0.1:8000`
- Physical phone: `http://YOUR_COMPUTER_LAN_IP:8000`

For a physical phone, connect the phone and computer to the same Wi-Fi network.
On Windows, run `ipconfig` and use the Wi-Fi adapter's IPv4 address. Start
FastAPI on `0.0.0.0`, then verify
`http://YOUR_COMPUTER_LAN_IP:8000/api/v1/health` in the phone browser. Do not
use `127.0.0.1` on a physical phone because that address refers to the phone.

`EXPO_PUBLIC_API_TIMEOUT_MS` controls the request timeout in milliseconds and
defaults to `5000`. Expo public variables are embedded in the client, so never
put API keys or secrets in them. Restart Expo after changing environment
variables.

## Install and run

```powershell
Set-Location "C:\Users\user\Documents\ChatGPT\multimedia project\multimedia-ai-assistant\frontend\mobile"
npm.cmd install
npm.cmd start -- --lan
```

Use the Expo Go build matching SDK 57 on the physical Android phone.

## Checks

```powershell
npm.cmd run typecheck
npm.cmd test
npx.cmd expo-doctor
```

## Sprint 1 connection-screen verification

Automated results:

- Passed: TypeScript.
- Passed: 7 Jest tests across 2 suites.
- Passed: Expo Doctor, 21/21 checks.
- Passed: Android development bundling.
- Passed: ViewSense palette text contrast, 5.35:1 to 16.02:1.
- Passed: Expo-compatible safe-area implementation; the deprecated React
  Native `SafeAreaView` warning was removed.

Computer-side environment verified on 2026-11-07:

- Branch: `feature/mobile-dashboard`.
- Wi-Fi IPv4: `192.168.1.210`.
- Ignored local mobile URL: `http://192.168.1.210:8000`.
- Backend health and the Expo SDK 57 LAN manifest responded successfully.

Phone results on the current ViewSense screen:

- Passed: Expo Go SDK 57 opened the app on the Samsung.
- Passed: the eye mark was proportional with no visible tile; `ViewSense`,
  `Visual voice assistant`, the connection card, primary action, and disclosure
  were visible without clipping at the normal text size.
- Passed: with the backend running, `Check again` briefly displayed the checking
  state and returned to `Backend connected`.
- Passed: with the backend stopped, the spinner and visibly muted `Checking...`
  button appeared, followed by `OFFLINE`, `Backend unavailable`, and the
  friendly `5 seconds` timeout message.
- Passed: after FastAPI restarted, `Check again` recovered to
  `Backend connected`.
- Passed: expanding `Connection details` exposed service, version, environment,
  endpoint, and timeout.
- TalkBack confirmed: the connected summary and `Check again` button/hint were
  announced, the logo was not announced separately, and the expanded disclosure
  was announced approximately as `Collapse connection details, button. Shows
  service and backend information.`
- Large text passed at the maximum Samsung font size after the responsive header
  fix: the complete logo, `ViewSense` on one line, and `Visual voice assistant`
  were reachable and readable; scrolling reached the status, actions, and
  expanded details; text wrapped without obvious horizontal clipping.

Remaining verification limitations:

- Whether a second tap is blocked while a health request is pending was not
  directly confirmed on the phone.
- Exact corrected TalkBack header speech is inconclusive because voice
  transcription was inaccurate. Code inspection confirms the label is
  `ViewSense. Visual voice assistant.` with the `header` role.
- Later M1-02 TalkBack observations confirmed the collapsed disclosure control
  and backend checking/unavailable status changes.
- Exact TalkBack behavior for the newer bottom-tab navigation remains pending
  physical-phone verification; the connection-screen observations above remain
  valid.

The floating gray gear visible in Expo Go is Expo's development Tools button,
not application UI. No gear or settings control exists in the mobile source.

The header uses an exact copy of the approved square ViewSense lockup and clips
the eye mark at render time without stretching it. The page matches the source
artwork's sampled cream background so the crop blends without a visible tile.
Launcher and splash assets are intentionally unchanged. A true transparent
treatment requires an official icon-only transparent PNG or SVG.

## M1-02 mobile navigation

The app now uses React Navigation 7 bottom tabs for three destinations:

- **Home** preserves the verified ViewSense connection screen, including its
  request timeout, retry, disclosure, cancellation, and announcements.
- **Stream** was verified as an honest placeholder during M1-02. M1-03 replaces
  it with the camera-permission foundation documented below; it still does not
  mount a camera or start a LiveKit session.
- **History** is an honest placeholder. It does not claim that sessions,
  questions, or answers exist.

The selected tab has text, weight, background, and accessibility-state cues, so
selection does not depend on color alone. Tab items are at least 48 logical
pixels tall, remain outside screen scroll content, scale their labels, and use
the native tab role and selected state supplied by React Navigation. Android
Back is configured with history behavior: it should return through previously
visited tabs before leaving the initial Home route.

Automated results for M1-02 on 2026-11-07:

- Passed: TypeScript (`npm.cmd run typecheck`).
- Passed: 9 Jest tests across 2 suites (`npm.cmd test`).
- Passed: focused tests switch to both placeholders, expose selected states,
  and confirm that leaving and returning Home does not issue another health
  request.
- Passed: Expo Doctor, 21/21 checks (`npx.cmd expo-doctor`).
- Passed: Android production bundling, 835 modules (`npx.cmd expo export
  --platform android`).

Phone checks still pending for M1-02:

- Passed: Home, Stream, and History were visible on the Samsung, with Home
  visibly selected. The initial font-glyph tab icons rendered as missing boxes;
  after replacement with glyph-free React Native shapes, all three icons were
  visible on the Samsung.
- Passed: Stream and History each opened on the Samsung, displayed their honest
  not-implemented placeholder, and visibly selected the corresponding tab.
- Passed: returning from History to Home restored the ViewSense connection
  screen and visibly selected Home.
- Passed: Android Back followed the visited-tab history from Home to History,
  History to Stream, and Stream to Home. At the Home boundary, another Back
  press exited the running app instead of cycling tabs.
- Maximum system text size initially exposed clipped bottom-tab labels. After
  sizing the tab bar from the active font scale and bottom safe-area inset, the
  Samsung showed complete Home, Stream, and History labels and visible icons
  above the Android navigation area. Home, Stream, and History all remained
  reachable and readable without reported clipping.
- TalkBack partially passed: it announced backend checking/unavailable status
  changes, Home/Stream/History tab names and tab role, selected states, and the
  `Check again` button with its hint. Activating Stream also read its honest
  not-implemented message. Activating History read its honest disconnected
  message, and focusing its content read that message again. On Home, swipe
  navigation followed the core order connection summary → `Check again` →
  collapsed `Connection details`, with the friendly five-second unavailable
  message. Swipe navigation reached Home, Stream, and History, and announced
  Home as selected. The transcript included the Expo Tools overlay and was not
  clear enough to verify the exact complete traversal order or header wording;
  those remain inconclusive.

Do not mark these phone checks passed until they are observed on the Samsung.
Backend connectivity was unavailable during this navigation check and was not
recorded as passed for the current session.

## M1-03 camera permission

Stream now checks camera permission without prompting and requests it only after
the user activates `Allow camera access`. The screen distinguishes checking,
requestable, denied-but-retryable, blocked, granted, and failure states. When
permission is blocked, `Open settings` opens the app's Android settings page;
permission is refreshed when the app returns to the foreground.

M1-03 itself did not mount `CameraView`. M1-04, documented below, now mounts a
local preview only after explicit activation. Neither task requests microphone
or storage access, captures media, or starts streaming. The Expo camera config
plugin is configured with `microphonePermission: false` and
`recordAudioAndroid: false`. Barcode scanning is also disabled because it is
outside the current scope.

Automated results for M1-03 on 2026-11-07:

- Passed: TypeScript (`npm.cmd run typecheck`).
- Passed: 12 Jest tests across 3 suites (`npm.cmd test`).
- Passed: focused tests cover checking without a prompt, an explicit grant
  request, duplicate-request prevention, requestable denial, settings launch,
  foreground refresh, and AppState listener cleanup.
- Passed: Expo configuration resolves `android.permission.CAMERA` only; no
  Android microphone permission is present.
- Passed: Expo Doctor, 21/21 checks (`npx.cmd expo-doctor`).
- Passed: Android production bundling, 843 modules (`npx.cmd expo export
  --platform android`).
- Passed: refreshed LAN manifest and Android development bundle returned HTTP
  200 after restarting Metro with a clean resolver cache.

Expo Go and native-build boundary:

- Expo SDK 57 documentation lists `expo-camera ~57.0.6` as included in Expo Go,
  so the runtime Android permission states and actions can be tested there.
- Expo Go is the installed native host. Its camera permission may already have
  been affected by another Expo project, which can limit which first-request
  states are reproducible without changing the Expo Go app permission.
- The `app.json` camera explanation, microphone exclusion, and barcode setting
  apply only when a new custom development or production binary is built. A
  JavaScript bundle does not verify those native settings.
- Do not clear all Expo Go data just to reset a permission; that would disrupt
  other Expo Go projects. Use Android's per-permission settings when a specific
  denial or blocked state needs testing.

Samsung observations for M1-03:

- Passed: after camera access was denied, ViewSense displayed `Open settings`.
  The action opened Android settings; granting camera access there and returning
  to ViewSense automatically refreshed the screen to `Camera permission
  granted` with `Start preview`, without restarting the app.

Remaining Samsung checks for M1-03:

- User-triggered camera request and grant; Expo Go already had camera access
  during the observed session, so the initial request was not reproduced.
- A distinct requestable-denial retry through `Try camera permission again`;
  the verified settings flow does not establish this separate path.

## M1-04 local camera preview

When camera permission is granted, Stream now offers `Start preview`. The rear
camera is the default. `CameraView` mounts only while Stream is focused, the app
is active, and the user has explicitly started it. `Stop preview`, leaving
Stream, backgrounding the app, or losing permission unmounts the camera. A new
explicit Start action is required after returning.

The controls stay outside the image. `Switch camera` remains disabled until the
camera reports ready; a camera mount or unsupported-facing failure stops the
preview and shows a recoverable error. The screen states: `Preview only. Video
is not being streamed or saved.` No capture, recording, storage, microphone,
LiveKit, or backend-media code was added.

Automated results for M1-04 on 2026-11-07:

- Passed: TypeScript (`npm.cmd run typecheck`).
- Passed: 17 Jest tests across 3 suites (`npm.cmd test`).
- Passed: mocked-camera tests cover explicit start, rear default, switch gating,
  switching, stop, blur/background unmount, required restart, and recoverable
  camera initialization failure. A revoked-permission refresh also keeps the
  camera unmounted and restores the denied recovery flow. These tests do not
  prove real camera hardware.
- Passed: Android production bundling, 844 modules (`npx.cmd expo export
  --platform android`).
- Passed: LAN manifest and Android development bundle returned HTTP 200.
- Not run: Expo Doctor, because M1-04 changed no dependency or Expo/native
  configuration. M1-03's 21/21 result remains the relevant configuration check.
- Limitation: the navigation test suite passes but React Navigation emits a
  delayed-transition `act(...)` warning in Jest; no assertion fails.

Samsung observations for M1-04:

- Passed: entering Stream did not open a permission prompt. Permission was
  already granted, and `Start preview` appeared without mounting a camera image.
- Passed: after preview was running, `Stop preview` removed the image.
- Passed: switching Home → Stream left preview stopped.
- Passed: backgrounding and reopening left preview stopped until the user
  explicitly restarted it.
- Passed: the physical rear camera was the default; `Switch camera` changed to
  the front camera and back to the rear camera.
- Passed: at maximum Samsung system font size, `Start preview`, `Stop preview`,
  and `Switch camera` remained readable and reachable by scrolling.
- TalkBack passed for the observed preview controls: it read `Start preview`
  with the explanation that it starts a local camera without recording or
  streaming, and read `Stop preview` with the corresponding stop/unmount hint.

Remaining Samsung checks for M1-04:

- Automatic TalkBack announcements for preview starting, active, stopped, and
  error status remain unverified separately from the confirmed button speech.

## Sprint 1 mobile summary

- **M1-01 connection screen:** functionally complete and verified for loading,
  connected, unavailable, retry recovery, responsive large text, and core
  TalkBack output. Exact corrected header speech and direct confirmation that
  repeated taps are blocked remain limitations documented above.
- **M1-02 navigation:** functionally complete and verified on Samsung for all
  tabs, selected states, glyph-free icons, Android Back behavior, maximum text,
  and core TalkBack navigation. Exact complete TalkBack traversal order and
  header wording remain inconclusive.
- **M1-03 camera permission:** implemented and automated checks passed. Samsung
  verified no automatic prompt on entry plus denial → settings → grant →
  foreground refresh. The initial user-triggered grant and the distinct
  requestable-denial retry remain unverified because Expo Go already held or
  transitioned to other permission states.
- **M1-04 local preview:** functionally complete for Sprint 1 and verified on
  Samsung for explicit start, rear default, front/rear switching, stop,
  tab/background release, explicit restart, maximum text, and Start/Stop
  TalkBack labels and hints. Automatic preview-status announcements remain
  unverified; mocked tests do not prove every camera initialization failure on
  physical hardware.

No preview media is captured, recorded, saved, streamed, or sent to LiveKit or
the backend. Native permission configuration still requires a custom
development or production build for verification; Expo Go verifies runtime
behavior only.

## Sprint 2 Android development-build preparation

The project now includes the SDK 57-compatible Expo development client and the
official LiveKit React Native native modules and config plugins. This is native
build preparation only: the app does not request a LiveKit token, join a room,
publish the camera, or stream media yet.

`livekit-client` is pinned to `2.22.0`. It satisfies the React Native SDK's
supported `^2.20.0` range without the newer release's Node 22.22-only
dependency, so installs remain compatible with the project's verified Node
22.19 environment. The transitive React DOM package is also constrained to
19.2.3 so its React peer matches Expo SDK 57 instead of selecting React DOM
19.3 and producing an invalid npm dependency tree.

The WebRTC native dependency can contribute Android microphone permission even
when the app does not use audio. Sprint 1 therefore blocked
`android.permission.RECORD_AUDIO`. M1-06 deliberately removes that exclusion
and declares the permission through the speech-recognition plugin. The app asks
for microphone access only after the user activates `Start listening`; LiveKit
still does not capture or publish audio.

`eas.json` contains an internal Android development profile. Creating the APK
with Expo Build requires an Expo account and uses that account's build quota;
availability and possible cost depend on the account plan. No cloud build has
been started. A local Windows build does not require an Expo account, but it
requires Android Studio and SDK tools, `adb`, and a supported JDK 17 setup.

After installing a development APK, start Metro for it with:

```powershell
npm.cmd run start:dev-client -- --lan
```

Expo Go cannot load the LiveKit or speech-recognition native modules. Native
plugin and permission behavior must be verified in the generated development
build.

Preparation checks on 2026-11-08:

- Passed: Expo dependency versions are current for SDK 57.
- Passed: the npm dependency tree is valid with LiveKit client 2.22.0 and
  React/React DOM 19.2.3.
- Superseded by M1-06: native config introspection originally marked Android
  `RECORD_AUDIO` for removal. The current configuration deliberately includes
  it for explicit speech input; screen-sharing service permission remains
  disabled.
- Passed: TypeScript, 18 Jest tests across 3 suites, Expo Doctor 21/21, and an
  Android JavaScript export of 844 modules.
- Pending: native Android compilation and installation. This computer does not
  currently expose Android SDK/`adb` tooling or the recommended JDK 17, and no
  Expo cloud build was started.
- Pending: LiveKit token and room integration. No local `backend/.env` was
  present during this check; this does not establish whether a teammate or
  deployed backend environment is configured.

## Sprint 2 device speech output

The reusable `expo-speech` service remains available for later answer playback,
but the temporary production `Speech test` controls were removed when Home was
reorganized into the Assistant question composer. ViewSense does not speak a
recognized question as though it were an answer. The service still validates
installed voices, rejects overlapping requests, and supports cleanup by its
owner.

The reusable service accepts a BCP-47 language and validates a matching device
voice. Current app locales map to `en-US` and `ar-LB`; there is no production
TTS control yet. This service does not request microphone access, call an AI
service, or publish media.

The following TalkBack and Speak/Stop evidence is historical from the removed
temporary test UI. Android may mix, duck, or interrupt TalkBack and app speech,
so full audio coordination is not guaranteed when answer playback is added.

Historical automated checks on 2026-11-08, before the demo UI was removed:

- Passed: TypeScript and 25 Jest tests across 4 suites.
- Passed: 7 focused mocked-speech tests cover no automatic speech, explicit
  activation, overlap prevention during startup and playback, unavailable
  voices, native errors, TalkBack-compatible Speak and Stop controls,
  navigation cleanup, and background cleanup. Mocked APIs do not prove audible
  device output.
- Passed: Expo dependency check and Expo Doctor 21/21.
- Passed: Android JavaScript export, 849 modules.
- Superseded by M1-06: the speech-output-only configuration removed Android
  `RECORD_AUDIO`; the current development-build configuration includes it for
  user-triggered speech input.
- Samsung observed: `Speak` reads user-entered text, and `Stop` interrupts
  active speech. With TalkBack enabled, selecting either control announces its
  explanation; double-tapping `Speak` reads the entered text and double-tapping
  `Stop` interrupts playback.
- Pending on Samsung: speech cleanup during navigation and backgrounding,
  unavailable-language and voice recovery, large-text layout, and native
  development-APK testing.

## Sprint 2 device speech input

Home includes an Assistant question composer using
`expo-speech-recognition` 57.0.0, the package line documented for Expo SDK 57.
Recognition and microphone permission requests begin only after `Start
listening` is activated. The screen provides `Stop listening`, an editable
transcript, honest listening/error states, denial and Android-settings
recovery, permission refresh after returning to the app, and cancellation when
Home loses focus, the app backgrounds, or the component unmounts.

The composer prevents recognition from starting while the reusable device
speech service owns audio. Recognition uses `en-US` in English and `ar-LB` in
Arabic. Device support, dialect accuracy, and offline operation are not
promised. No recording persistence option is enabled, and audio or transcripts
are not stored, submitted to the backend, sent to LiveKit, or used by an AI
feature.

Android uses the configured system recognition service. It may require an
internet connection or process audio remotely; offline or on-device operation
is not claimed. TalkBack remains usable, but its spoken audio may be heard by
the microphone.

Implementation checks on 2026-11-08:

- Passed: 21 focused mocked tests cover explicit activation, permission
  request/settings recovery, editable recognition results, Stop, background
  and navigation cancellation, transcript retention/replacement, isolation from
  late older-session results, pending-permission cancellation, error/end
  recovery, TTS/recognition exclusion, and existing TTS behavior. These mocks
  do not prove microphone or recognition operation.
- Passed: TypeScript and 39 Jest tests across 6 suites.
- Passed: Expo dependency compatibility check for SDK 57.
- Passed: native config introspection includes camera and
  `android.permission.RECORD_AUDIO` and applies the speech-recognition plugin.
- Passed: Expo Doctor 21/21 and Android JavaScript export, 856 modules.
- Passed on Samsung development APK: ViewSense connects to LAN Metro; activating
  `Start listening` starts recognition; spoken English appears in the transcript
  box; an attempt with no recognized speech shows the retry message; `Stop
  listening` stops recognition and re-enables Start; recognized text is
  editable; and tab changes or backgrounding leave recognition stopped. The
  exact Stop status wording was not recorded.
- Fixed after Samsung observation: a new session preserves the existing
  transcript until that session produces non-empty recognized text. Failed,
  cancelled, and no-result sessions retain the previous text, while a successful
  new session replaces rather than appends it. Session guards prevent late
  results from an older session changing current text. Samsung retest passed:
  silent/no-result listening retained the previous text and successful
  recognition replaced it with the newly spoken question.
- Pending on Samsung: explicit microphone denial and settings recovery,
  TTS/recognition mutual exclusion, TalkBack labels and interaction, large-text
  layout. Backend availability is separate from speech recognition.

M1-06 review follow-up on 2026-11-08:

- Fixed: permission checks or prompts that finish after navigation,
  backgrounding, unmounting, or TTS activation cannot start recognition.
- Fixed: visible speech status text and its TalkBack accessibility label use the
  same computed message for both speech input and output.
- Fixed: native errors remain in a stopping state until the matching `end`, then
  expose recoverable error state with accurate Start/Stop availability.
  Cancellation drains its matching native `end` before another session can
  start, and idle navigation no longer replaces an unrelated status message.
- Fixed: native listener mocks now remove listeners realistically. Operation
  guards and cancellation draining prevent older session callbacks from
  changing or ending a newer session.
- Fixed: recognized text is editable while idle and locked during an active
  session, so interim results cannot overwrite simultaneous manual edits.
- Passed on Samsung: recognition did not activate after navigating away;
  silence returned the controls to a recoverable state; and transcript editing
  was blocked while listening but enabled after recognition stopped.
- Deliberate accessibility choice: checking/listening/finished status text is
  available in logical reading order but is not a live region. Automatically
  speaking those updates could compete with TTS or be captured by the active
  microphone. Exact TalkBack/audio interaction still needs device evidence.
- Pending device evidence: first-time permission-dialog AppState behavior,
  TalkBack audio pickup, TTS/recognition exclusion, and large-text layout.

## User-facing mobile structure

- **Home:** ViewSense Assistant question composer with localized English/Arabic
  microphone controls and an editable question while idle. It states
  `Question answering is not connected yet`; there is no inactive or misleading
  Ask/Send control.
- **Camera:** the existing `Stream` route now has the visible label `Camera`.
  Its permission, preview, camera switching, and lifecycle cleanup behavior is
  unchanged.
- **History:** retains the honest not-connected placeholder with no fabricated
  records.
- **Settings:** contains backend health status, retry, and the connection-details
  disclosure previously shown on Home.

Navigation, screen, status, error, and accessibility copy is centralized in
`src/localization`. English is the launch default, while Arabic and RTL can be
selected in Settings. Backend Arabic answering remains a separate integration
dependency.

Samsung verification after this reorganization passed for the four visible
tabs, question transcription, cancellation when switching to Camera without a
late change to the previous transcript, and the presence of connection
diagnostics in Settings. Maximum-font verification of the four-tab layout is
still pending.

Automated reorganization checks on 2026-11-08:

- Passed: TypeScript (`npm.cmd run typecheck`).
- Passed: 40 Jest tests across 6 suites (`npm.cmd test`). The known delayed
  React Navigation/camera state-update warnings still appear after successful
  assertions.
- Passed: Android JavaScript export, 857 modules (`npx.cmd expo export
  --platform android --output-dir dist`). This validates bundling, not physical
  device layout or native recognition/camera operation.

## English and Arabic interface

Settings provides an accessible English/`العربية` radio selector. English is
the default on every app launch. The choice is intentionally session-only:
this project has no existing suitable key-value storage dependency, and none
was added solely for language persistence.

App copy, status and recovery messages, navigation labels, and accessibility
labels/hints are centralized under `src/localization`. Arabic content uses RTL
text and layout direction, while technical values such as URLs, service names,
versions, and environment values retain LTR presentation. React Navigation 7's
runtime `direction` support is used with component-level text direction, so the
app does not repeatedly call React Native's global `I18nManager.forceRTL` and
does not require a restart when the in-app language changes.

Arabic recognition uses the BCP-47 locale `ar-LB` (Lebanese Arabic). The
configured Android recognition service may use the network and can reject that
locale; offline operation and dialect accuracy are not promised. The reusable
TTS service validates an installed Arabic voice, preferring `ar-LB` and then an
installed Arabic-language voice. Voice dialect and quality depend on the
device. There are no TTS demo controls and no question is presented or spoken
as an AI answer.

Changing language first cancels active recognition and stops app-owned TTS.
Transcript text is preserved. If active TTS cannot be stopped, the switch is
not applied and Settings shows a recovery message.

Pending Samsung verification: Arabic translations and RTL presentation across
all four destinations, Arabic TalkBack labels, `ar-LB` recognition and its
unavailable-locale recovery, mixed Arabic/Latin technical values, Arabic voice
availability for future TTS use, and the maximum-font four-tab layout. Native
Android permission dialogs continue to follow the device/system localization;
they are outside the JavaScript screen catalog.

Automated localization checks on 2026-11-08:

- Passed: focused interface switching, RTL direction, transcript retention,
  speech cancellation before switching, failed-stop recovery, `ar-LB`
  recognition configuration, localized unsupported-recognizer errors, and
  Arabic TTS voice selection/unavailable-voice recovery.
- Passed: TypeScript and 46 Jest tests across 8 suites. The existing delayed
  React Navigation/camera `act(...)` warnings remain non-failing limitations of
  the test harness.
- Passed: Android JavaScript export, 859 modules. This does not verify Arabic
  layout, TalkBack pronunciation, recognition, or TTS voices on physical
  hardware.
- Not run: Expo Doctor or a native rebuild because dependencies and Expo/native
  configuration did not change.

Sprint 1 review checks on 2026-11-08:

- Fixed: a failed camera-permission refresh now invalidates any cached grant,
  shows the recoverable permission error with `Check permission again`, and
  prevents the local preview until a later check succeeds.
- Passed: the focused regression test starts from a verified grant, simulates
  a failed foreground refresh, and confirms that preview is removed, the error
  state is shown, recovery remains available, and `Start preview` is absent.
- Passed: TypeScript (`npm.cmd run typecheck`).
- Passed: 18 Jest tests across 3 suites (`npm.cmd test`).
- Passed: Android production bundling, 844 modules (`npx.cmd expo export
  --platform android`).

## Restart commands verified on Windows

Backend:

```powershell
Set-Location "C:\Users\user\Documents\ChatGPT\multimedia project\multimedia-ai-assistant\backend"
& ".\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Mobile development server:

```powershell
Set-Location "C:\Users\user\Documents\ChatGPT\multimedia project\multimedia-ai-assistant\frontend\mobile"
$env:EXPO_NO_TELEMETRY = "1"
npm.cmd start -- --lan
```
