# Phase 7D.3 — dashboard stored JPEG display

The existing evidence timeline now includes a thumbnail/placeholder for each
observation, including individual members of grouped rows. Timestamps, objects,
OCR, grouping, object/text search, ordering/pagination and separate semantic
search retain their existing behavior. Available thumbnails open a named native
dialog with Close/Escape interaction and a best-effort face-blurring explanation.
No live-video face blurring, inference, storage or retention changes were made.

The operator explicitly authorized same-session viewer reads for this phase.
The existing `GET /sessions/{session_id}/observations/{observation_id}/image`
now accepts owner and owner-issued viewer credentials for that session only.
Deletion remains owner-only. Storage still requires the owner's explicit camera
and image-storage consent; dashboard reads grant no consent. Original/raw media
has no retrieval path in this interface.

The client fetches binary JPEGs with an Authorization header, `cache: no-store`,
cookies omitted, no referrer and redirects rejected. It checks MIME, JPEG magic
and the existing 200,000-byte limit before creating a temporary browser object
URL. The `<img>` source never contains an API path, credential or public URL.
No images/credentials are placed in localStorage, IndexedDB, a service worker
cache or application disk storage.

Each displayed image has a five-second memory lease. Old URLs are revoked and
pixels removed before each authenticated revalidation, even if the next request
is slow or fails. 404/disabled/expired/deleted/unconsented responses and decode
failures show a placeholder; 401/403 clear session display through the existing
auth-error handler. A local deadline also removes images at capture age 180
seconds or earlier session expiry. Consent withdrawal/session end learned through
session refresh disables thumbnails immediately. Disconnect, unmount, client or
capture changes, hidden pages, pagehide and offline events revoke URLs and abort
requests. Generation checks discard late responses; StrictMode restart is
supported. Enlargement uses the same leased URL and clears with it.

## Validation

- Full dashboard Vitest suite: **98 passed** (18 files).
- TypeScript check and Vite production build passed. Vite reports its existing
  large-chunk warning; no bundling/dependency changes were introduced.
- PostgreSQL image/privacy/transaction regression selection: **47 passed**,
  one existing Starlette deprecation warning. Tests used only the uniquely owned
  disposable test database, subsequently removed; no development data reset.
- Coverage includes bearer-only access, foreign-session denial, viewer GET and
  owner-only DELETE, expiry/deletion/revocation/disabled backend responses, JPEG
  validation, cancellation, URL revocation, late responses, five-second leases,
  earlier session expiry, StrictMode, decoder failure and rendered UI states.
- `git diff --check` passed. No live backend restart, private-image retrieval,
  physical browser/keyboard/visual inspection, commits or pushes performed.

There is no push invalidation endpoint: remote deletion/revocation is discovered
on the next five-second revalidation. Images can briefly show a checking
placeholder during revalidation. Browser-local expiry uses capture/session
timestamps; server authorization/retention checks remain authoritative. Face-blur
accuracy remains a separate physical validation, not established by these tests.

## Restart (PowerShell)

Stop only the existing backend and dashboard dev server with Ctrl+C in their
owning terminals. Keep PostgreSQL and LiveKit running. Migration 0009 is already
applied. In the backend terminal:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
$env:PRIVATE_IMAGE_STORAGE_ENABLED = 'true'
& .\scripts\start-viewsense-postgres.cmd
```

In the dashboard terminal:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\frontend\dashboard'
npm.cmd run dev -- --port 5173 --strictPort
```

Reload the dashboard at the existing allowed origin and connect with the usual
owner-issued viewer credential. Use the existing backend address. If serving a
production build instead, use the already verified `npm.cmd run build` output
with the existing serving setup. No Flutter rebuild or database migration is
needed. Opt in from the phone only when desired; absent consent correctly gives
placeholders rather than silently enabling storage.
