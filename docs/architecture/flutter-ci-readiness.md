# Flutter CI readiness (Wave 8)

## Workflow

File: `.github/workflows/flutter-regression.yml`

| Check | Setting |
|-------|---------|
| Trigger | `push` to `develop` (paths: `frontend/mobile_flutter/**`, workflow file); `workflow_dispatch` |
| Runner | `ubuntu-latest` |
| SDK | Flutter **3.24.5** stable (`subosito/flutter-action@v2`) |
| Working dir | `frontend/mobile_flutter` |
| Steps | `dart format` (non-blocking) → `pub get` → `gen-l10n` → `analyze` → `test` |

## Operator / bidirectional tests (included in `flutter test`)

- `test/operator_messages_test.dart`
- `test/operator_message_publisher_test.dart`
- `test/livekit_session_events_test.dart`
- Shared fixture: `tests/fixtures/livekit_data_contract.json` (relative path from package)

## Local execution status (audit machine)

| Item | Status |
|------|--------|
| `flutter` on PATH | **No** — tests **NOT RUN** locally |
| `gh auth status` | **Not logged in** — cannot list or trigger workflow runs |
| Workflow execution on GitHub | **NOT VERIFIED** in this environment |

## To verify CI (team)

1. `gh auth login` (authorized maintainer only).
2. `gh workflow run flutter-regression.yml --ref develop`
3. `gh run list --workflow=flutter-regression.yml --limit 5`
4. Inspect logs for `gen-l10n`, `analyze`, and `flutter test` exit codes.

Do **not** commit secrets or tokens to trigger CI.