# Phase 7D.2.1 — PostgreSQL transaction ownership

## Confirmed trigger and correction

The regression test failed before the fix with `OutOfOrderTransactionNesting`.
Thread A opened a transaction on the shared registry/store/memory connection.
Thread B entered a second transaction on that connection, becoming a savepoint
inside A's transaction. A exited before B. psycopg rejected the non-LIFO exit;
both context exits failed and PostgreSQL remained `INTRANS`. Subsequent reads
left that outer transaction idle, retaining row locks. The retained locks explain
the blocked independent retention/image workers seen in the physical diagnosis.
This occurs even with autocommit enabled: autocommit alone is insufficient.
A deliberately unsafe adapter in the new test reproduces both the exception
and leaked server transaction, then closes only its disposable test connection.

`PsycopgSqlConnection` now holds one reentrant ownership lock for the entire
transaction context and for every standalone execute. The registry uses that
same lock, so registry reads/writes, frame/Q&A history, visual-memory writes and
duplicate refresh cannot enter another thread's transaction. Same-thread nested
transactions remain valid savepoints. Cleanup retains its independent adapter;
each image operation retains its own independent connection and consent checks.

Runtime SQL connections use autocommit outside explicit transactions, a five-
second connection/ownership wait, two-second PostgreSQL lock timeout, ten-second
statement timeout and fifteen-second idle-transaction backstop. Migration
connections retain their existing explicit commit behavior. No schema change.

Synchronous exceptions, including `BaseException` cancellation, unwind through
psycopg rollback. Async worker cancellation signals cooperative cancellation at
SQL boundaries and before commit, and drains its thread before returning (even
when repeatedly cancelled). Completed commits cannot be undone. Lock/statement
timeouts roll back; workers retry on their existing cadence. Image-slot callbacks
release capacity after failed work. Image cleanup is attempted even when metadata
cleanup fails. Lost database connections still require operator recovery/restart;
this change does not introduce a connection pool or transparently replay writes.

## Counters and consent

`GET /api/v1/capabilities` adds `storage_metrics.cleanup` and
`storage_metrics.images`. These contain aggregate counts/booleans only: runs,
failures, cleared rows/images, timeouts, missing preview, busy slot, submission,
expired/future capture, consent/session denial, capture-before-consent,
anonymization rejection, changed consent, snapshot/retention rejection, stored
images and storage errors. No IDs, OCR, face boxes, credentials, SQL or raw
exceptions are exposed. Anonymization rejection is aggregated; no per-face
failure details are retained. The existing five-second cleanup interval remains.

Flutter inspection and 62 passing tests confirm selected opt-in serializes
`image_storage:true`; explicit revocation serializes false while preserving
camera/microphone/live-stream fields. Failed updates retain the displayed
previous consent. Start-after-Stop defaults off. The observed physical false
consent is valid and is not evidence of a Flutter defect. No Flutter changes
were needed in this phase. Capability enablement never grants session consent.

## Validation and remaining limits

Final selected backend run: **366 passed, 6 skipped, 1 failed**, one existing
Starlette deprecation warning, 22.31 seconds. The failure is the unchanged
`test_grounding_find_quality.py::test_history_filtered_by_target` assertion:
it expects `dog (2 minutes ago)` but unchanged output is
`Yes, I saw a dog earlier (2 minutes ago).` It also fails independently.
The six optional tests require an explicitly configured real OpenCLIP checkpoint;
no models were downloaded/configured for this change.

Coverage includes all PostgreSQL integration modules plus transaction ownership,
worker recovery, image anonymization/storage, ingestion similarity, cleanup,
session stores/registry, retention/deletion, frame/history API, grounding and
migration guards. New tests exercise concurrent actual ingestion persistence,
duplicate refresh, bilingual Q&A writes, registry authentication, image writes
and independent cleanup. They verify separate-connection visibility, no idle
transactions/SQL lock waiters, bounded ownership/SQL waits, rollback and reuse
after errors, repeated cancellation, worker shutdown draining, lock-timeout
recovery, image-slot recovery and revocation during background anonymization.
Flutter: **62 passed**. `git diff --check` passed.

All destructive integration fixtures ran only in a uniquely created
`viewsense_test_7d21_*` database with the existing safety fingerprint gate. The
runner removes only that database after its connections close. No development
tables, sessions or consent were modified. No backend restart, phone install,
real-camera retest or development lock termination was performed. Existing
processes need the controlled restart below to use the corrected code.

## Subsequent physical checkpoint — operator reported

Phase 7D.2.1 physical validation: **9/10 checks passed; Arabic Q&A untested**.
Six actual JPEG images persisted in PostgreSQL. Cleanup runs increased from
3 to 7 and two previously expired observation rows were automatically deleted.
Cleanup failures and lock timeouts were both zero. At inspection, both database
connections were normally idle (not idle in transaction), with no blockers.
Historical retrieval, English Q&A and response times passed.

These results were supplied by the operator after the implementation-time
validation above; no additional tests or functionality changes were made while
saving this checkpoint. JPEG persistence demonstrates storage, not face-blurring
accuracy. Physical face-blurring accuracy, explicit consent revocation, JPEG
expiration and Arabic regression validation remain outstanding. Deletion of
expired observation rows does not independently establish the JPEG expiry path.

Checkpoint scope preserves Phase 7D stored-JPEG face anonymization and privacy
safeguards, Phase 7D.1 localized mobile consent, and Phase 7D.2.1 transaction
ownership/worker recovery. Live-video face blurring remains audit-only and is
not claimed as implemented. Credentials, `.env`, model weights, private images,
logs, temporary files and unrelated benchmark reports are excluded from commit.

Changed production files: `app/db/psycopg_adapter.py`, `app/db/worker.py`,
`app/services/sessions/postgres_registry.py`, `app/services/sessions/cleanup.py`,
`app/services/memory/cleanup.py`, `app/services/storage/private_images.py`,
`app/api/v1/capabilities.py`. Tests: the new PostgreSQL transaction-ownership and
worker-recovery modules, plus capability tests. Earlier Phase 7D/7D.1 edits in
the working tree are preserved.

## Controlled restart (PowerShell)

Stop the backend using Ctrl+C in its owning terminal. An old pre-fix process
can hang while draining blocked SQL. If it does, inspect the process owning port
8000 below; stop only the verified ViewSense uvicorn backend. Do not terminate
PostgreSQL backends, reset Docker volumes or manually delete development rows.

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
$backendPid = (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess
if ($backendPid) {
    Get-Process -Id $backendPid | Select-Object Id,ProcessName,Path,StartTime
}
```

Only after verifying it is the old ViewSense backend, if Ctrl+C has not stopped it:

```powershell
if ($backendPid) { Stop-Process -Id $backendPid }
```

Migration 0009 is already applied; do not reapply/reset data for this fix. Keep
the existing PostgreSQL and LiveKit containers running. Start in this terminal:

```powershell
$env:PRIVATE_IMAGE_STORAGE_ENABLED = 'true'
& .\scripts\start-viewsense-postgres.cmd
```

In a second terminal, check aggregate recovery without credentials:

```powershell
$caps = Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/capabilities'
$caps.storage_metrics | ConvertTo-Json -Depth 4
Start-Sleep -Seconds 6
(Invoke-RestMethod 'http://127.0.0.1:8000/api/v1/capabilities').storage_metrics | ConvertTo-Json -Depth 4
```

Cleanup runs should increase. Previously expired observations should disappear
through automatic cleanup; do not delete them manually. Existing image-storage
consent remains authoritative. Reconnect the phone/session and opt in only if
desired. No Flutter rebuild is needed for these backend-only corrections.
