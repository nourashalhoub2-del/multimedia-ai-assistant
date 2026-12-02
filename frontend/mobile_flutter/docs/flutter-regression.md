# Flutter regression (local or CI)

## Prerequisites

- Flutter SDK stable on `PATH` (`flutter --version`).
- Backend **not** required for unit/widget tests.

## Commands

```bash
cd frontend/mobile_flutter
flutter pub get
flutter gen-l10n
flutter analyze
flutter test
```

Key suites: `test/capabilities_test.dart`, `test/answer_language_guard_test.dart`, `test/voice_question_client_test.dart`, `test/voice_question_controller_test.dart`.

## CI

`.github/workflows/flutter-regression.yml` runs the same steps on `ubuntu-latest` when `frontend/mobile_flutter/**` changes.

## Audit machine status

If `flutter` is **not** on PATH, report **NOT RUN** (no pass claim).
