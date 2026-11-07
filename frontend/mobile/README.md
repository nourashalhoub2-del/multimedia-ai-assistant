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
