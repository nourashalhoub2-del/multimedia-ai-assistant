# Phase 7D.1 — mobile image-storage consent

The Flutter consent switch is optional and initially off. English and Arabic
text explains local backend storage (at most 180 seconds), detected-face blurring,
no face recognition, and missed-face risk. Native switch semantics expose the
label, explanation, state and tap action; update results are live regions.
The active-session switch uses the owner-authenticated consent replacement route
and preserves camera, microphone, live-stream and media-persistence fields.
Failed updates keep the previous choice and allow retry. Stop still withdraws
all consent and ends the session. A new session after Stop starts with storage off.

The backend capability report adds only `private_image_storage_enabled`; it is
true only when both configuration and the existing storage service are present.
Absent, malformed, disabled and failed reports disable opt-in. A capability
change never withdraws existing consent; revocation remains available while on.
Legacy schema rejection retries only an explicit `extra_forbidden` validation
error for `image_storage:false`, retaining all other fields. Opt-in never falls
back to omission. No inference, retention, recording or dependency changes.

## Validation

- `flutter test --no-pub test/owner_session_test.dart test/camera_screen_test.dart test/capabilities_test.dart`: **62 passed**. Includes 13 new consent/capability cases and existing camera lifecycle regressions.
- Existing Python environment: `python -B -m pytest tests/test_capabilities_and_runtime.py -q --no-header --basetemp <unique-workspace-temp-directory>`: **8 passed**, one existing Starlette deprecation warning.
- `flutter analyze --no-pub`: 40 SDK deprecation info notices, no warnings/errors; exit 1 because infos are fatal by default.
- Additional privacy guards: four passed; the existing no-logging guard fails on the unchanged `lib/diagnostics/warning_diagnostics.dart` debug logger (also present in HEAD). No unrelated logging changes made.
- `git diff --check` passed. No APK build, device installation, physical TalkBack/face-blur review, live database migration or backend restart performed.

## Restart and rebuild (PowerShell)

From the repository root, stop the current backend with Ctrl+C in its terminal.
Keep LiveKit running. The migration is additive; do not reset the database.

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker start viewsense-postgres-dev
Set-Location backend
$py = 'C:\viewsense-models\backend-demo312\Scripts\python.exe'
& $py -B -c "import os; from app.config import get_settings; from app.db.migrate import main; os.environ['DATABASE_URL']=get_settings().database_url; raise SystemExit(main(['--apply']))"
if ($LASTEXITCODE -ne 0) { throw 'Migration failed' }
Set-Location ..
$env:PRIVATE_IMAGE_STORAGE_ENABLED = 'true'
& .\scripts\start-viewsense-postgres.cmd
```

In a second terminal (the LAN address matches the existing launcher; change it
if this computer's address changes):

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\frontend\mobile_flutter'
flutter gen-l10n
flutter build apk --debug --no-pub --dart-define=VIEWSENSE_API_BASE_URL=http://10.0.0.18:8000/api/v1/
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
$adb = 'D:\dev\Android-SDK\platform-tools\adb.exe'
& $adb devices
$serial = Read-Host 'Connected Android device serial'
& $adb -s $serial install -r .\build\app\outputs\flutter-apk\app-debug.apk
```

Open ViewSense; explicitly opt in and start a camera/live-stream session.
Rebuild/reinstall is needed for Dart changes; restarting the backend alone does
not update Flutter. These instructions are supplied for the operator; no live
backend restart, migration, phone install or private-image retrieval was performed.

## Authorized metadata check

Use only your own consenting inspection session. Obtain its session ID and owner
credential from its authenticated session-creation response in your controlled
test harness. The production mobile owner token is intentionally memory-only;
the app provides no token export. Do not add logging or attempt token extraction.
For physical phone capture, use an authorized local debugger to inspect that
session's in-memory `OwnerSession` without printing/persisting the credential.

Run in PowerShell 7; enter the owner token at the hidden prompt, not in shell
history. Observation metadata includes OCR, so use a controlled scene.

```powershell
$base = 'http://127.0.0.1:8000/api/v1'
$sid = ([guid](Read-Host 'Your consenting session UUID')).ToString()
$ownerToken = Read-Host 'Owner bearer token for that session' -AsSecureString
$headers = @{ Authorization = 'Bearer ' + [System.Net.NetworkCredential]::new('', $ownerToken).Password }
$page = Invoke-RestMethod -Uri "$base/sessions/$sid/observations?limit=20&order=desc" -Headers $headers
$page.observations | Select-Object observation_id,captured_at,processed_width,processed_height
```

The HTTP metadata route does not expose image availability. This optional
read-only local database-admin command shows stored-byte counts, capture age,
expiry and tombstones for **that session only**, never image bytes. It uses
the container's configured local PostgreSQL user/database, without printing
credentials. Run only with authorized local database-admin access:

```powershell
$sql = "SELECT observation_id,captured_at,LEAST(purge_after,captured_at + interval '180 seconds') AS image_expires_at,octet_length(anonymized_jpeg) AS jpeg_bytes,image_storage_blocked FROM visual_observations WHERE session_id = '$sid'::uuid ORDER BY captured_at DESC LIMIT 20;"
$sql | docker exec -i viewsense-postgres-dev sh -c 'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

## Retrieve one JPEG for physical inspection

Choose an observation with non-null `jpeg_bytes` younger than 180 seconds.
The existing owner-only route enforces session/consent/expiry checks. Viewer
tokens cannot retrieve images. A 404 can mean disabled, absent, expired or
revoked storage; 503 means the service is unavailable. Storage is selective,
so consent does not guarantee a JPEG for every observation.

```powershell
$oid = ([guid](Read-Host 'Observation UUID from this session')).ToString()
$jpegPath = Join-Path ([System.IO.Path]::GetTempPath()) ('viewsense-inspect-' + [guid]::NewGuid().ToString('N') + '.jpg')
Invoke-WebRequest -Uri "$base/sessions/$sid/observations/$oid/image" -Headers $headers -OutFile $jpegPath -ErrorAction Stop
Invoke-Item -LiteralPath $jpegPath
```

Inspect actual face regions, including small/background faces. Automatic blur
can miss faces; it is not guaranteed anonymization. Close the image viewer,
then remove this explicitly created inspection copy:

```powershell
Remove-Item -LiteralPath $jpegPath
$headers.Clear()
$ownerToken.Dispose()
Remove-Variable ownerToken,headers
```

The downloaded copy is outside backend retention and cannot be recalled by
revocation. Never commit it. Revoke using the active-session switch and repeat
the scoped metadata check: stored byte counts should become null; the JPEG
route should return 404. Physical phone/TalkBack and real-face blur inspection
remain operator checks, not established by synthetic Flutter tests.
