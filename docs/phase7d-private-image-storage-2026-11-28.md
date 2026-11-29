# Phase 7D — private anonymized observation images

Branch: `feature/privacy-image-storage`; parent checkpoint `da2a3b7` (Phase 7C).
No commit/push, model downloads, dependency upgrades or paid/cloud services.
Dashboard image display and historical text questions remain deferred.

## Local resources and anonymization

Verified existing demo runtime OpenCV **4.10.0** and loadable bundled human
frontal/profile Haar cascades under
`C:\viewsense-models\backend-demo312\Lib\site-packages\cv2\data`.
No assets are copied into the repository. The anonymizer loads them lazily,
uses frontal/profile/mirrored-profile localization, de-duplicates overlapping
face regions, pads each face by 35%, reduces its pixels to 2x2 and applies a
strong Gaussian blur. JPEG quality 70, longest side 640, maximum 200,000 bytes.
Encoding strips original EXIF; original files/pixels never go to persistent storage.
No face descriptors, identities, recognition or biometric matching are produced.

Only clean, successfully detected captures with useful objects (>=0.35) or OCR
text qualify. Independent pixel checks reject dark/flat frames. Missing assets,
exceptions, bad dimensions, encoding failure or an unmatched detected person
skip image persistence. Each detected person requires a separately localized
face in its box; occluded/back-facing people without a match cause the entire
image to be skipped. Live detection, OCR, embeddings and answers still proceed.

## Consent and API extension

`PRIVATE_IMAGE_STORAGE_ENABLED` defaults to **false**. PostgreSQL session and
visual-memory backends are required when enabling it. Separately, consent adds
`image_storage`, default **false**, to the existing `POST /api/v1/sessions` and
owner-only `PUT /api/v1/sessions/{session_id}/consent`. These are full consent
replacements: omitted flags become false. Require a truthful accessible consent
prompt before setting this flag; this phase adds no mobile consent UI.
`media_persistence` remains restricted to false; camera/live consent alone is
insufficient. Grants apply only to captures at/after that consent record.

New owner-only routes:

- `GET /api/v1/sessions/{session_id}/observations/{observation_id}/image`: binary
  JPEG, `Cache-Control: no-store, private`, `nosniff`; no public/signed/static URL.
  Missing, expired, deleted, disabled or unconsented images return 404.
- `DELETE` on that path: idempotent 204, clears bytes and tombstones the
  observation against in-flight restoration, including later duplicate refresh.

Missing/revoked/expired credentials return 401; foreign-session and viewer
credentials return 403. Error responses use the existing application envelope.
Missing PostgreSQL image service returns 503. The existing consent endpoint
revokes storage by setting `image_storage:false`; camera withdrawal and session
end also clear image bytes transactionally. Existing session deletion removes
observations, including their bytes. Re-grant cannot restore earlier images.

## Persistence, consistency and expiry

Additive migration **0009** adds `image_storage` to consent records and
`anonymized_jpeg BYTEA` plus `image_storage_blocked` to `visual_observations`.
The migration verifier permits BYTEA only for this exact migration/table/column;
other binary/media/biometric/secret columns remain forbidden. Migrations 0001–0008
are unchanged. Apply 0009 before starting the updated PostgreSQL backend.

The payload resides on its exact observation row: its session, capture timestamp,
expiry, OCR, objects, embedding and full provenance share the same identity.
Writes compare capture time and complete evidence JSON atomically. A concurrent
refresh/enrichment invalidates a candidate; every refresh clears old pixels
in the same transaction as metadata replacement. Similar captures do not inherit
old pixels. Exact/near duplicates skip new image work, so a refreshed stationary
observation may have no persisted image until a later distinct useful capture.
Analysis metadata and historical answers continue normally.

One bounded background slot accepts completed distinct captures after current
publication and warnings. Busy slots drop image work; no image backlog or live
inference scheduling change. Metadata is snapshotted; raw RGB stays only in RAM.
Each operation owns its SQL connection. Consent is checked before anonymization
and again under the session lock before writing; the consent-record ID must
still match, including across revoke/re-grant. Manual deletion blocks late writes.
Session locks use NO KEY UPDATE to coexist with observation foreign-key checks.

Reads/writes exclude capture age >=180 seconds and honor shorter stored expiry.
The existing independent five-second cleanup worker clears image bytes even
when legacy metadata has a longer TTL or storage is subsequently disabled.
Normal observation cleanup deletes the entire row. Recovery cleanup catches up
after backend/database downtime; no new frames/dashboard polling are needed.

## Privacy limitations and validation scope

Haar localization can miss faces, particularly small, rotated or occluded faces;
object detection can also miss people. This is best-effort anonymization, not a
guarantee of anonymity. Background faces with no successful localization can
remain visible. Blurring does not hide clothing, surroundings or readable private
text. Local database administrators can read stored JPEGs; no application-level
encryption is added. PostgreSQL deletion is logical: WAL, MVCC versions and
backups may retain prior bytes under their own policies. Bytes already delivered
to a client cannot be recalled. No physical Samsung/privacy recall benchmark or
new response-time measurement was performed; opt-in CPU contention remains to be
checked on the target machine. Defaults keep image storage off.

Tests use synthetic pixels. New PostgreSQL tests apply additive migrations and
create/delete only uniquely owned synthetic sessions; they do not truncate tables.
An additional existing registry-contract run inadvertently invoked its safeguarded
`pg_conn` reset fixture on disposable **viewsense_test**; this exceeded the intended
no-reset scope. No development database, container or volume was reset or modified.
Migration 0009 is applied only to the test database, not `viewsense_dev`.

Final focused run: **685 passed, zero failures, one skipped**, one existing
Starlette/AnyIO deprecation warning, in **26.93 seconds**. The skip is the old
`test_visual_memory.py` PostgreSQL-discoverability placeholder, not an image or
PostgreSQL test. The final selection excludes the registry reset fixture.
It includes the new anonymization/storage modules plus migration verifier/runner/
static guards, historical confidence and targeted answers, visual memory, image
similarity ingestion, OCR freshness, current-frame selection, grounding, retrieval
routing, session authorization and evidence deletion regressions.

New tests cover actual synthetic-pixel blur/JPEG encoding, local cascade loading,
unresolved people, dark/empty/unusable frames, fail-closed exceptions, default-off
consent, bounded background work, duplicate exclusion, exact OCR/object/embedding
association, consent replacement through HTTP, revoke/re-grant races, refresh and
same-capture enrichment, deletion tombstones, session end, unauthorized/viewer
access, 179.999/180-second boundaries, automatic cleanup and independent Python
process persistence. No real-camera face detection accuracy is established.
An earlier focused run passed 123 tests; an intermediate broader run exposed a
missing test fixture dependency, corrected before the final result. An existing
migration test's hardcoded missing version 0009 was updated to 9999 so it still
tests a genuinely missing migration. `git diff --check` passed.

## Changed files (19)

| Area | Files |
| --- | --- |
| Private image implementation | `backend/app/services/vision/image_anonymizer.py`, `backend/app/services/storage/private_images.py`, `backend/app/api/v1/images.py` |
| Integration and consent | `backend/app/api/router.py`, `backend/app/config.py`, `backend/app/main.py`, `backend/app/schemas/sessions.py`, `backend/app/services/sessions/postgres_registry.py`, `backend/app/services/vision/ingestion.py` |
| Integrity and cleanup | `backend/app/services/memory/visual_memory.py`, `backend/app/services/memory/cleanup.py` |
| Migration and narrow verifier exception | `database/migrations/0009_private_observation_images.sql`, `backend/app/db/migration_verifier.py` |
| Tests | `backend/tests/test_private_image_anonymizer.py`, `backend/tests/integration/postgresql/test_private_image_storage.py`, `backend/tests/test_migration_verifier.py`, `backend/tests/test_migration_runner.py` |
| Documentation | This report, `docs/session-auth-contract.md` |

Detector/OCR/STT/VLM models, warning logic, inference cadence, Flutter/legacy
mobile/dashboard source and the Phase 7C checkpoint reports are unchanged.

## Restart (PowerShell)

Stop the backend with Ctrl+C in its owning terminal. Keep LiveKit running.
The migration command reads the ignored local `.env` through existing Settings;
it does not print credentials or replace data.

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\backend'
$py = 'C:\viewsense-models\backend-demo312\Scripts\python.exe'
docker start viewsense-postgres-dev
& $py -B -c "import os; from app.config import get_settings; from app.db.migrate import main; os.environ['DATABASE_URL']=get_settings().database_url; raise SystemExit(main(['--apply']))"
if ($LASTEXITCODE -ne 0) { throw 'Migration failed; backend not restarted' }
Set-Location ..
Remove-Item Env:VIEWSENSE_HISTORY_TRACE -ErrorAction SilentlyContinue
$env:PRIVATE_IMAGE_STORAGE_ENABLED = 'true'
& .\scripts\start-viewsense-postgres.cmd
```

The flag enables capability only; each session still needs explicit camera and
`image_storage:true` consent. To disable capability, stop the backend, set
`$env:PRIVATE_IMAGE_STORAGE_ENABLED='false'`, and use the same launcher. Disabling
the capability is not consent revocation; revoke the session flag to clear bytes
immediately. Cleanup continues while capability is off.
