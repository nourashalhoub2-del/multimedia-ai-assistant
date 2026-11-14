# Flutter SDK install (Windows) — Task 12 readiness

**Audit machine status:** `flutter` **not on PATH** (Wave 10).

## Install (team)

1. Download stable **3.24.x** from [flutter.dev](https://docs.flutter.dev/get-started/install/windows).
2. Add `flutter\bin` to user `PATH`.
3. Run `flutter doctor` and install Android SDK / accept licenses.
4. Repo pin: `.github/workflows/flutter-regression.yml` uses **3.24.5**.

## Verify this project

```powershell
cd frontend\mobile_flutter
flutter pub get
flutter gen-l10n
flutter analyze
flutter test
flutter build apk --debug --dart-define=VIEWSENSE_API_BASE_URL=http://<LAN_IP>:8000/api/v1/
```

**Physical device verification** is a separate step after APK install (`remote-android-device-readiness.md`).