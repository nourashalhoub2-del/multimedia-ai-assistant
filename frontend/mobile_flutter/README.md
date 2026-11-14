# ViewSense — Flutter app

Flutter rewrite of the ViewSense mobile client. It lives alongside the Expo app in
`frontend/mobile`, which remains the working client until the migration is complete.

## Current scope

- Home, Camera, History and Settings screens with bottom-tab navigation.
- Centralized English/Arabic localization (ARB files + `flutter gen-l10n`), with RTL layout for Arabic.
- Language picker in Settings (session-only, like the Expo app; follows the device language by default).
- ViewSense branding: existing logo, cream/navy/teal palette (mirrors `frontend/mobile/src/theme.ts`).
- Accessibility: headings, labelled controls, 48dp touch targets, text-scaling support, contrast checks in tests.
- Explicit camera, microphone and live-stream consent choices sent to the
  protected session-creation endpoint before a local rear-camera preview.
- Server-generated session IDs and an owner bearer credential kept in memory
  only; consent withdrawal and session end are attempted when preview stops.
- Camera lifecycle cleanup on Stop, tab exit, app inactivity and widget disposal.

The camera increment declares Android camera permission. Debug builds also have
development network access for session creation; release/profile builds do not
opt into cleartext LAN traffic. The camera boundary does not expose
photo capture, video recording, image streaming to Dart, file storage, network
upload, LiveKit, or microphone use. Preview starts only after the user checks the
camera consent and the backend creates a protected session.

**LiveKit publisher (Task 29):** when live-stream consent is checked, the app
requests `POST /api/v1/livekit/token` with the owner bearer (`role=publisher`),
connects via `livekit_client`, publishes camera and/or microphone per consent,
shows a **Live** indicator, and stops tracks on Stop, tab change, or app pause.
Requires `MEDIA_STREAMING_ENABLED` on the backend and a native `flutter run`
build (not widget-only tests).

**Task 31 (HTTP Q&A / frames / history):** with an active owner session from the
Camera tab, History calls `GET /frames`, `GET /history`, and `POST /questions`
with the in-memory bearer (`lib/api/session_data_client.dart`). Build with
`--dart-define=VIEWSENSE_API_BASE_URL=https://<host>/api/v1/`.

**Not implemented yet:** speech recognition and text-to-speech. Settings has a user-started **backend
features** check (`GET /api/v1/capabilities`; no credentials, nothing runs automatically). Dashboard pairing
is blocked on decision D2. Live streaming stays disabled until server-side
revocation and the related retention decisions are complete.

## Android

- Application ID: `com.viewsense.flutterdev` (distinct from the Expo app, so both can be installed side by side).
- App label: `ViewSense Dev`.

## Commands

```sh
flutter pub get      # also regenerates lib/l10n/app_localizations*.dart
flutter gen-l10n
flutter analyze
flutter test
flutter build apk --debug
flutter run
```

### Physical Android device (LAN)

```sh
flutter build apk --debug \
  --dart-define=VIEWSENSE_API_BASE_URL=http://<LAPTOP_LAN_IP>:8000/api/v1/
adb install -r build/app/outputs/flutter-apk/app-debug.apk
```

See `docs/architecture/remote-android-device-readiness.md`. **Task 62** adds bounded HTTP retry, pending question queue, and LiveKit reconnect helpers — UI does not claim delivery until HTTP succeeds.

Configure the development backend without checking an address into source:

```sh
flutter run --dart-define=VIEWSENSE_API_BASE_URL=http://192.168.x.x:8000/api/v1/

Voice questions (Task 35) use the History tab after starting a session **with microphone consent** on the Camera tab. The backend must enable `VOICE_QUESTIONS_ENABLED=true` (dev/test). Real STT/TTS requires approved on-server models — not verified in CI.
```

The current consent text and `2026-11-draft` policy version are development-only
until decision D5 is approved.

## Localization

- Edit `lib/l10n/app_en.arb` (template) and `lib/l10n/app_ar.arb`; keep keys identical
  (`test/localization_test.dart` enforces this).
- Use `AppLocalizations.of(context)` in widgets; never hardcode user-facing strings.
- Use directional APIs (`EdgeInsetsDirectional`, `AlignmentDirectional`) so layouts mirror in RTL.

## Structure

```
lib/
  app.dart                     MaterialApp, theme, locale wiring
  main.dart
  l10n/                        ARB sources + generated AppLocalizations
  localization/                LocaleController / LocaleScope, device-locale resolution
  camera/                      local preview-only camera boundary
  navigation/app_shell.dart    Bottom-tab shell (IndexedStack + NavigationBar)
  screens/                     home, camera, history, settings
  theme/                       colors and ThemeData
  widgets/                     shared layout, placeholder card, logo mark
test/                          navigation, localization, accessibility, Android config tests
```
