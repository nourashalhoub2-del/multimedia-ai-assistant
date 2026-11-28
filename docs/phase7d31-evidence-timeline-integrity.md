# Phase 7D.3.1 — evidence timeline and JPEG integrity

## Findings

Storage already rejects quality issues, failed detection, evidence-free frames,
and independently dark/empty pixels. No policy or inference changes were needed.
Read-only aggregate inspection found 0 stored JPEGs and 0 quality/status
violations in the configured database; earlier captures cannot be verified.
Synthetic PostgreSQL regressions confirm dark, blurry, empty and evidence-free
captures have NULL JPEG columns while their metadata remains available.

## Changes and contract

- Observation JSON adds `has_stored_image`; optional `stored_images_only=true`
  filters in PostgreSQL before pagination. Existing object/text/time filters and
  ordering combine with it. Availability checks JPEG existence, tombstones,
  current camera/image consent, active session and 180-second capture expiry.
  Disabled/image-free stores return no stored-image matches. Current/live
  observations reject this history-only filter. No JPEG bytes enter JSON.
- Timeline renders one compact missing-image fallback per group. Only members
  advertised as having JPEGs create binary leases. Metadata remains visible.
- JPEG GET accepts optional `captured_at`. The dashboard always sends its exact
  displayed ISO capture. SQL matches session, observation ID and capture in one
  read; stale captures return 404. Existing callers remain compatible.
- Duplicate IDs use incoming records before grouping. Superseded responses are
  discarded, capture changes remount leases, captions show exact timestamps,
  and hover/accessibility details identify the observation ID.
- Existing authentication, owner-only deletion, consent, expiration, revocation,
  no-store binary access and memory-only browser leases remain unchanged.
  Availability is a snapshot; five-second image revalidation remains authoritative.

Changed production files: backend `api/v1/{images,observations}.py`,
`services/memory/{query,visual_memory}.py`, `services/storage/private_images.py`;
 dashboard `api/client.ts`, `components/{EvidenceTimeline,StoredObservationImage}.tsx`,
`panels/{dashboardView,storedImage}.ts`, `styles.css`; focused regression tests.
Earlier working-tree edits were preserved.

## Validation and limitations

104 dashboard tests passed; TypeScript/Vite build passed. Backend focused suite:
83 passed, 1 skipped. PostgreSQL image/API suite: 26 passed using synthetic pixels
in an owned disposable database, subsequently removed. Tests cover capture-bound
reads, duplicates, combined filters/pagination, metadata, and existing privacy.
The query fake now understands added SQL parameters, uses a fixed clock, and
retains historical fixtures for six hours to cover its 300-minute search window.

A broader exploratory run found three failures in unchanged
`test_visual_memory_recent.py`: its legacy fake expects four parameters while
existing production SQL passes six. Those unrelated mocks remain unchanged.
Existing Starlette deprecation/Vite chunk warnings remain. Physical Samsung
revalidation is pending. No process restart, dependency changes, commits or pushes.

## Restart (PowerShell)

Stop backend/dashboard with Ctrl+C in their owning terminals. Repository root:

```powershell
$env:PRIVATE_IMAGE_STORAGE_ENABLED = 'true'
.\scripts\start-viewsense-postgres.cmd
```

Dashboard terminal, from `frontend/dashboard`:

```powershell
npm.cmd run dev -- --port 5173 --strictPort
```

Reload/reconnect. Keep PostgreSQL/LiveKit running. No migration or Flutter rebuild.
