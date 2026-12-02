# Frame Ingestion Contract — proposal D12-B (development/test only)

| Field | Value |
|---|---|
| Status | **Proposed; implemented behind a flag; awaiting team decision D12** |
| Date | 2026-11-10 |
| Flag | `FRAME_INGESTION_ENABLED=false` (default). When false the route is **not mounted** |
| Scope | Owner-authenticated upload of single, consented camera frames for analysis |
| Unchanged | `/frames/process` stays absent. `GET /frames` is unchanged. No Flutter sender exists |

D12 asked whether frames should come from a backend LiveKit worker or an authenticated upload. LiveKit can't be verified yet (Docker approval). This proposal adds a narrow authenticated upload so the vision pipeline can be exercised end to end in development. It does not decide the production design.

## 1. Endpoint

`POST /api/v1/sessions/{session_id}/frames`

| Item | Rule |
|---|---|
| Auth | `Authorization: Bearer <owner credential of this session>`. Viewer → 403; other session → 403; ended or expired → 401 |
| Body | Raw image bytes (no multipart, no base64). Read in chunks and abandoned once it exceeds `FRAME_MAX_BYTES` (default 2 MiB) |
| `Content-Type` | `image/jpeg`, `image/png` or `image/webp`; must match the sniffed format |
| `X-Captured-At` | Required. RFC 3339 with an offset. Older than `FRAME_MAX_AGE_SECONDS` (30) or more than 5 s in the future → 422 |
| `X-Request-ID` | Optional, `[A-Za-z0-9._-]{1,64}`, echoed. Invalid or absent → server-generated UUID |
| Consent | Session `active` and `consent.camera == true`, checked **before** the bytes are read. Re-checked between pipeline stages and again before storing |

### Response 200

```json
{
  "request_id": "req-123",
  "session_id": "…",
  "status": "complete | partial | unavailable | duplicate",
  "frame_id": "… | null",
  "stored": true,
  "detection_status": "ok | unavailable | failed | null",
  "ocr_status": "ok | unavailable | failed | null",
  "detections": [{"label": "door", "confidence": 0.9, "bbox": {"x_min": 0, "y_min": 0, "x_max": 0.5, "y_max": 1, "coordinate_space": "normalized_image"}}],
  "ocr_lines": [{"text": "EXIT", "confidence": 0.95, "language": "en", "bbox": {…}}],
  "quality_score": 0.62,
  "issues": ["ocr_not_configured"],
  "quality_issues": ["image_too_dark"],
  "timings_ms": {"decode": 3.1, "detection": 0.0, "ocr": 0.0}
}
```

- `unavailable`: nothing could analyse the frame. **No evidence is created** and `stored` is false. This is never reported as "nothing there".
- `duplicate`: byte-identical to one of the last 8 frames of this session, **or** CLIP-nearest to a recent stored embedding within `FRAME_EMBEDDING_DUPLICATE_MAX_DISTANCE` (cosine distance). Near-duplicates add issue `near_duplicate`. In both cases the frame isn't stored again and refers to the earlier `frame_id`.
- Image bytes, pixels and hashes are never returned, stored or logged.

### Errors (body `{"error", "message"}`; messages never echo content)

| Status | `error` |
|---|---|
| 401 | `unauthorized` |
| 403 | `forbidden`, `consent_required`, `consent_withdrawn` (withdrawn during processing; result discarded) |
| 409 | `session_not_active` |
| 413 | `frame_too_large` |
| 415 | `unsupported_media_type`, `frame_mime_mismatch`, `frame_unsupported_format` |
| 422 | `frame_empty`, `captured_at_required`, `captured_at_invalid`, `frame_timestamp_too_old`, `frame_timestamp_in_future`, `frame_corrupt`, `frame_dimensions_*`, `frame_too_many_pixels` |
| 429 + `Retry-After` | `frame_rate_limited` (default 30/min per session), `frame_sampling_interval` (default 1 frame/s), `frame_in_flight` |
| 503 + `Retry-After: 1` | `frame_backpressure`: `FRAME_MAX_CONCURRENT` (default 2) frames already being processed across all sessions |

An invalid or stale frame doesn't consume the sampling interval, but it still counts toward the per-minute limit.

## 2. Storage and retention

| Data | Where | Lifetime |
|---|---|---|
| Raw bytes / pixels | Request memory only | Discarded after the response |
| Derived evidence (labels, boxes, OCR text, provenance) | `MemoryStore` (≤ `FRAME_MAX_STORED_PER_SESSION`, oldest evicted) and in-memory visual memory | Deleted on `POST /sessions/{id}/end`; deleted by the cleanup sweep once the session is no longer active; visual memory also expires after `VISUAL_MEMORY_RETENTION_SECONDS` |
| Q&A history | `MemoryStore` | Unchanged (decision D9) |

## 3. Safety properties (tested in `tests/test_frame_ingestion_api.py`)

- Route absent by default; startup refuses the flag outside development/test or with legacy auth.
- No processing without camera consent. Withdrawal mid-inference discards the result.
- Every step has a timeout (`VISION_STEP_TIMEOUT_SECONDS`). A timed-out step is `failed` with `issue: "timeout"`.
- Bounded everywhere: body size, pixels, per-session rate, sampling, one in-flight frame per session, global concurrency, stored frames per session, tracked sessions.
- Application logs carry status codes and latencies only. **Known limitation:** uvicorn's access log prints request paths, which contain the session ID, as it already does for every session route.

## 4. Open points for the team

1. Accept D12-B for development, or require the LiveKit worker path (D12-A) before any upload.
2. Mobile sender: none exists. If accepted, it must sit behind a build-time flag **and** a per-session opt-in, never start automatically, and send at most `FRAME_MIN_INTERVAL_MS`.
3. Session IDs in access logs: consider a path-redacting access-log formatter for all routes.
