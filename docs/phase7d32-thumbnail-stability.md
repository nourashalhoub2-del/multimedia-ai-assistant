# Phase 7D.3.2 — thumbnail stability checkpoint

Checkpoint saved on 2026-11-28 for branch `feature/privacy-image-storage`.
Preserves the implemented Phase 7D corrections, including dashboard stored-image
display, evidence/capture integrity and thumbnail stability. Earlier phase reports
describe their validation at implementation time; this checkpoint records the
latest operator-reported physical validation.

## Confirmed cause

`StoredImageLease.refresh()` previously cleared pixels and revoked the old URL
before every binary request, then created a new URL even for identical JPEGs.
Timeline groups used the first observation ID as their React key: a new first
observation therefore remounted every thumbnail in that group. The compact group
fallback always said unavailable, masking pending requests. Duplicate visibility
resume events also called `start()` which unconditionally stopped the lease.

## Correction

- Authenticated JPEG renewal starts one second before the five-second privacy
  deadline. This is overlap for image authorization, not a longer lease or a
  change to session polling, inference or streaming. Each response's validity
  ends five seconds from its **request start**, or earlier capture/session expiry.
- A separate hard timer revokes pixels if renewal is slow. It is never postponed
  by a pending request, duplicate resume or failed renewal. A successful renewal
  of identical bytes keeps the existing object URL and enlarged image stable.
- 404, network/service failure and decoder rejection immediately clear URLs.
  401/403 also stop renewal and notify the existing session-auth handler.
  Capture/session expiry clears pixels, cancels requests and rejects late bytes.
- Loading, refreshing, unavailable, expired and unauthorized states are distinct.
  Groups retain one compact fallback; overlapping groups retain React keys while
  individual image keys still include exact observation ID and capture time.
- Stored-only refreshes remove expired/unavailable records. Image-loss events
  remove their exact capture immediately. A page already in flight cannot restore
  a capture rejected during that request. Consent withdrawal clears stored-only
  results. A subsequent fresh query can restore a transiently unavailable image.
- Metadata remains in the normal timeline. API authorization, binary no-store
  access, 180-second retention, filters, pagination, Escape and browser cleanup
  remain in place. No AI/model/threshold or dependency changes.

## Association versus detector classification

Each renewal uses its lease's exact observation ID and ISO capture timestamp;
parallel leases cannot share another capture's pixels. The existing PostgreSQL
HTTP/SQL tests verify capture mismatch returns 404. Captions and accessible text
retain time/ID for operator comparison. If that exact capture is correct but its
predicted object label is wrong, investigate detector classification; a different
capture is an association defect. No specific physical YOLO error is established
by these synthetic tests, and no detector change was made.

## Validation

Dashboard: **123 passed**; TypeScript and production build passed. PostgreSQL:
**26 passed**, including capture-bound reads, consent, expiration, auth and
stored-only filters/pagination, using synthetic images and an owned disposable
DB removed afterward. Existing Vite chunk-size/Starlette warnings remain.
Diff whitespace check passed. These automated results are from the completed
validation; no tests were rerun for checkpoint saving.

Physical validation reported by the operator: **4/6 passed, 2 partial, zero
failures**. Previous physical validation confirms image persistence, stored-image
display, face blurring in tested examples, consent revocation, expiration,
English/Arabic Q&A and acceptable response times. This evidence applies to the
tested examples and does not establish complete face-detection coverage.

## Known limitations

- Minor thumbnail flickering remains but is acceptable.
- Occasional unnecessary thumbnail clearing remains.
- Possible false-positive OpenCV face detection may unnecessarily blur non-face
  regions.
- Face detection does not guarantee complete anonymity.

This checkpoint commits the appropriate existing source, tests and documentation
without functionality changes, additional tests or optimization. Credentials,
private images, model files, logs, `.env` files and `tmp/` are excluded. No merge
or push is performed.

## Correction files

Changed files: dashboard `panels/storedImage.ts`,
`components/StoredObservationImage.tsx`, `components/EvidenceTimeline.tsx`,
`panels/dashboardView.ts`, their focused tests, and this report.

## Restart

Frontend-only correction: stop the dashboard with Ctrl+C in its owning terminal.
From the repository root:

```powershell
npm.cmd --prefix frontend/dashboard run dev -- --port 5173 --strictPort
```

Reload/reconnect the dashboard. Keep backend, PostgreSQL and LiveKit running;
no migration or Flutter rebuild is required.
