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

**Not implemented yet (shown as honest placeholders):** speech recognition,
text-to-speech, LiveKit, and history. Settings has a user-started **backend
features** check (`GET /api/v1/capabilities`; no credentials, nothing runs automatically). Dashboard pairing
is blocked on decision D2. Live streaming stays disabled until server-side
revocation and the related retention decisions are complete.

## Android

- Application ID: `com.viewsense.flutterdev` (distinct from the Expo app, so both can be installed side by side).
- App label: `ViewSense Dev`.

## Commands

```sh
flutter pub get      # also regenerates lib/l10n/app_localizations*.dart
flutter analyze
flutter test
flutter build apk --debug
flutter run
```

Configure the development backend without checking an address into source:

```sh
flutter run --dart-define=VIEWSENSE_API_BASE_URL=http://192.168.x.x:8000/api/v1/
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
