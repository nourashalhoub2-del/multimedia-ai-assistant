# API Contract

| Field | Value |
|-------|--------|
| **Document version** | `0.1.0` |
| **Status** | Draft for team workshop (Members 1, 2, 3) |
| **Implementation** | Only `GET /api/v1/health` is implemented (M3-01). All other routes below are **specified, not implemented**. |
| **Security addendum** | `docs/session-auth-contract.md` (v0.2.0-proposed, pending approval): session-bound bearer auth and consent for all session-scoped routes. Routes in §4.1–4.4 are implemented over in-memory/mock services. |

**Base URL (local dev):** `http://127.0.0.1:8000`  
**API prefix:** `/api/v1`  
**Content-Type:** `application/json` unless noted.

---

## 1. Conventions

### 1.1 Safety and privacy

- No face recognition or person identification endpoints.
- Responses must **not** state or imply that an environment or route is “safe” to navigate.
- When evidence is weak, the API must surface **uncertainty** explicitly (see §5).
- Frame binary media and storage paths are **internal** (Member 2). Public responses use metadata and `evidence_refs` only unless the team agrees otherwise (**TBD**).

### 1.2 Timestamps

All datetimes are **ISO 8601** in UTC with `Z` suffix, e.g. `"2026-11-05T19:30:00Z"`.

### 1.3 Identifiers

| Name | Format | Notes |
|------|--------|--------|
| `session_id` | **UUID v4** (RFC 4122), lowercase hex with hyphens | **Proposed for v0.1.** Mobile or backend may generate on session start. **Team confirmation:** TBD in workshop. |
| `frame_id` | UUID v4 | Identifies one stored frame record. |
| `answer_id` | UUID v4 | Identifies one Q&A record. |
| `client_request_id` | UUID v4, optional | Idempotency / tracing from mobile; **support TBD** (M3). |

**Example `session_id`:** `"7c9e6679-7425-40de-944b-e07fc1f90ae7"`

### 1.4 Language field

Questions and answers include a `language` field:

- **Type:** string (BCP 47 primary language tag, simplified).
- **Required values for course demo:** `en` (English) **plus one additional language**.
- **Second language (team decision TBD):** `fr` (French) **or** `ar` (Arabic). Do not assume which is selected until Members 1 and 3 confirm STT/TTS and VLM coverage.
- **Default if omitted (TBD):** propose `en` for v0.1; confirm with Member 1.

| Code | Meaning |
|------|---------|
| `en` | English |
| `fr` | French (optional demo language — **TBD**) |
| `ar` | Arabic (optional demo language — **TBD**) |

Backend may return `422` if `language` is not supported.

### 1.5 Errors

All error bodies use `ErrorResponse`:

```json
{
  "error": "validation_error",
  "message": "Human-readable summary",
  "details": [
    {
      "loc": ["body", "session_id"],
      "msg": "field required",
      "type": "missing"
    }
  ]
}
```

| HTTP | `error` (typical) | When |
|------|-------------------|------|
| 422 | `validation_error` | Request schema validation failed |
| 400 | `app_error` | Domain rule failed (e.g. unknown session) |
| 401 | `unauthorized` | Missing/invalid auth (**see §8 — TBD**) |
| 503 | `service_unavailable` | VLM or dependency unavailable (optional degraded body — **TBD**) |
| 500 | `internal_error` | Unexpected server error |

---

## 2. Shared types

### 2.1 BoundingBox (normalized)

Axis-aligned rectangle in **normalized image coordinates** (origin top-left, relative to full frame dimensions after Member 2 orientation/normalization).

| Field | Type | Constraints |
|-------|------|-------------|
| `x_min` | number | `0.0 <= x_min < x_max <= 1.0` |
| `y_min` | number | `0.0 <= y_min < y_max <= 1.0` |
| `x_max` | number | |
| `y_max` | number | |
| `coordinate_space` | string | Constant: `"normalized_image"` |

**Example:**

```json
{
  "x_min": 0.12,
  "y_min": 0.05,
  "x_max": 0.88,
  "y_max": 0.42,
  "coordinate_space": "normalized_image"
}
```

**Team TBD:** whether OCR polygons are reduced to this AABB only or whether a future version adds `polygon` for quadrilateral OCR output.

### 2.2 OcrLine

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `text` | string | yes | Recognized text |
| `confidence` | number | yes | `0.0`–`1.0` |
| `language` | string | no | Detected line language (BCP 47); **detector TBD** (M2) |
| `bbox` | BoundingBox | yes | |

### 2.3 ObjectDetection

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `label` | string | yes | Class label from YOLO (Member 2 taxonomy) |
| `confidence` | number | yes | `0.0`–`1.0` |
| `bbox` | BoundingBox | yes | |

### 2.4 FrameEvidence (Member 2 → Member 3 internal shape)

This is the structured output Member 2’s pipeline produces and Member 3 consumes for retrieval and VLM prompting. Storage implementation is **Member 2**; field names are fixed by this contract unless changed in a future contract version.

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `frame_id` | string (UUID) | yes | |
| `session_id` | string (UUID) | yes | |
| `captured_at` | string (datetime) | yes | |
| `quality_score` | number | no | Frame quality metric from OpenCV pipeline (M2) |
| `ocr_lines` | array of OcrLine | yes | May be empty `[]` |
| `detections` | array of ObjectDetection | yes | May be empty `[]` |
| `clip_embedding_id` | string | no | Reference to pgvector row; **internal** |
| `storage_ref` | string | no | Internal file/object key; **must not** appear in mobile responses unless team approves |

**Example `FrameEvidence`:**

```json
{
  "frame_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "captured_at": "2026-11-05T19:30:12Z",
  "quality_score": 0.82,
  "ocr_lines": [
    {
      "text": "EXIT",
      "confidence": 0.91,
      "language": "en",
      "bbox": {
        "x_min": 0.35,
        "y_min": 0.10,
        "x_max": 0.55,
        "y_max": 0.18,
        "coordinate_space": "normalized_image"
      }
    }
  ],
  "detections": [
    {
      "label": "door",
      "confidence": 0.76,
      "bbox": {
        "x_min": 0.20,
        "y_min": 0.05,
        "x_max": 0.80,
        "y_max": 0.95,
        "coordinate_space": "normalized_image"
      }
    }
  ],
  "storage_ref": "storage/sessions/7c9e6679-7425-40de-944b-e07fc1f90ae7/frames/a1b2c3d4.jpg"
}
```

### 2.5 EvidenceRef (public reference in answers)

What clients (mobile/dashboard) receive to explain *why* an answer was given.

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `frame_id` | string (UUID) | yes | |
| `captured_at` | string (datetime) | yes | |
| `relevance_score` | number | no | `0.0`–`1.0` retrieval score |
| `ocr_snippets` | array of string | no | Short text used from this frame |
| `detection_labels` | array of string | no | Labels used from this frame |
| `thumbnail_url` | string | no | **TBD** — optional dashboard-only URL; may be omitted in v0.1 |

**Example:**

```json
{
  "frame_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "captured_at": "2026-11-05T19:30:12Z",
  "relevance_score": 0.87,
  "ocr_snippets": ["EXIT"],
  "detection_labels": ["door"]
}
```

### 2.6 Uncertainty

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `level` | string | yes | `low`, `medium`, or `high` |
| `reason_code` | string | no | Machine-readable, e.g. `weak_ocr`, `no_frames`, `vlm_timeout`, `conflicting_evidence` |
| `message` | string | yes | Spoken/displayed honest disclaimer; e.g. “I am not sure based on what the camera recently saw.” |

**Example (high uncertainty):**

```json
{
  "level": "high",
  "reason_code": "weak_ocr",
  "message": "I am not sure. I could not read clear text or objects in recent frames."
}
```

---

## 3. Implemented endpoints

### 3.1 GET `/api/v1/health`

Liveness check.

**Response 200**

```json
{
  "status": "ok",
  "service": "multimedia-ai-assistant-api",
  "version": "0.1.0",
  "environment": "development"
}
```

---

## 4. Planned endpoints (Week 2+ — specification only)

### 4.1 POST `/api/v1/livekit/token`

**Owner:** Member 3 (backend). **Consumer:** Member 1 (mobile publisher, dashboard viewer).

Issues a short-lived LiveKit access token. Credentials and server URL come from environment variables on the backend (**never** committed to git).

**Request body**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `session_id` | UUID v4 | yes | Binds token to assistant session |
| `role` | string | yes | `publisher` (mobile camera) or `viewer` (dashboard) |
| `participant_identity` | string | yes | Unique identity in room, e.g. `mobile-{session_id}` or `dashboard-{session_id}` — **exact pattern TBD** with Member 1 |
| `room_name` | string | no | If omitted, backend derives from `session_id` — **derivation rule TBD** (e.g. `assist-{session_id}`) |

**Example request**

```json
{
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "role": "publisher",
  "participant_identity": "mobile-7c9e6679-7425-40de-944b-e07fc1f90ae7"
}
```

**Response 200**

| Field | Type | Description |
|-------|------|-------------|
| `token` | string | LiveKit JWT |
| `room_name` | string | Room the client must join |
| `livekit_url` | string | WebSocket URL for client SDK — value from server config |
| `expires_at` | string (datetime) | Token expiry |

**Example response**

```json
{
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.example",
  "room_name": "assist-7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "livekit_url": "wss://YOUR-PROJECT.livekit.cloud",
  "expires_at": "2026-11-05T20:30:00Z"
}
```

**Team TBD (workshop):** LiveKit Cloud vs self-hosted; token TTL; whether `room_name` is always derived from `session_id`.

---

### 4.2 POST `/api/v1/questions`

**Owner:** Member 3. **Consumers:** Member 1 (STT → API → TTS), dashboard history.

Submit a user question for the current or recent session. Backend retrieves evidence (Member 2 interfaces / DB) and produces a grounded answer (VLM adapter, later milestones).

**Request body**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `session_id` | UUID v4 | yes | |
| `question_text` | string | yes | Min length 1, max length **TBD** (propose 500) |
| `language` | string | yes | `en`, `fr`, or `ar` per §1.4 |
| `client_request_id` | UUID v4 | no | Optional idempotency key |

**Example request**

```json
{
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "question_text": "What did the sign say?",
  "language": "en",
  "client_request_id": "f47ac10b-58cc-4372-a567-0e02b2c3d479"
}
```

**Response 200**

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `answer_id` | UUID v4 | yes | |
| `session_id` | UUID v4 | yes | |
| `question_text` | string | yes | Echo |
| `answer_text` | string | yes | Short answer for TTS; no safety navigation claims |
| `answer_source` | string or null | additive | `template`, `generation`, `formatted_generation`, or `verified_enrichment`; null for legacy unrecorded provenance |
| `generation_status` | string or null | additive | `not_requested`, `attempted`, `accepted`, `partial_verified`, `rejected`, or `fallback`; `accepted` means full generation; `partial_verified` means grounded baseline plus independently verified generated enrichment |
| `fallback_reason` | string or null | additive | Reason for template fallback; also returned in history and diagnostics |
| `generation_eligibility_reason` | string or null | additive | Scene eligibility, deterministic/quality gate, or precise runtime subreason (e.g. `insufficient_freshness_budget`, `frame_image_evidence_mismatch`, `model_load_failed`); also returned in history |
| `language` | string | yes | Language of `answer_text` |
| `uncertainty` | Uncertainty | yes | Always present |
| `evidence_refs` | array of EvidenceRef | yes | May be empty if nothing retrieved |
| `created_at` | string (datetime) | yes | |

**Example response (confident)**

```json
{
  "answer_id": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "question_text": "What did the sign say?",
  "answer_text": "The sign appears to say EXIT, based on recent camera evidence.",
  "language": "en",
  "uncertainty": {
    "level": "low",
    "reason_code": null,
    "message": "Answer based on recent frames with readable text."
  },
  "evidence_refs": [
    {
      "frame_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
      "captured_at": "2026-11-05T19:30:12Z",
      "relevance_score": 0.87,
      "ocr_snippets": ["EXIT"],
      "detection_labels": ["door"]
    }
  ],
  "created_at": "2026-11-05T19:30:45Z"
}
```

**Example response (high uncertainty)**

```json
{
  "answer_id": "c3d4e5f6-a7b8-9012-cdef-123456789012",
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "question_text": "What color is the car?",
  "answer_text": "I am not sure. I did not see a clear view of a car in recent frames.",
  "language": "en",
  "uncertainty": {
    "level": "high",
    "reason_code": "no_matching_evidence",
    "message": "I am not sure based on what the camera recently saw."
  },
  "evidence_refs": [],
  "created_at": "2026-11-05T19:31:02Z"
}
```

**Errors (examples):** `400` unknown session; `503` VLM unavailable — degraded response policy **TBD** (Member 3).

---

### 4.3 GET `/api/v1/frames`

**Owner:** Member 3 (API). **Data:** Member 2 (storage).

List stored frame **metadata** for a session (not necessarily raw images in v0.1).

**Query parameters**

| Param | Type | Required | Description |
|-------|------|----------|-------------|
| `session_id` | UUID v4 | yes | |
| `limit` | integer | no | Default **TBD** (propose 20, max 100) |
| `cursor` | string | no | Pagination cursor — **format TBD** |

**Example:** `GET /api/v1/frames?session_id=7c9e6679-7425-40de-944b-e07fc1f90ae7&limit=10`

**Response 200**

```json
{
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "frames": [
    {
      "frame_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
      "captured_at": "2026-11-05T19:30:12Z",
      "quality_score": 0.82,
      "ocr_preview": ["EXIT"],
      "detection_preview": ["door"]
    }
  ],
  "next_cursor": null
}
```

Full `FrameEvidence` MAY be returned on a detail endpoint in a later version — **TBD**.

---

### 4.4 GET `/api/v1/history`

**Owner:** Member 3 (API). **Data:** Member 2 / shared schema **TBD**.

Past questions and answers for a session (dashboard + mobile history UI).

**Query parameters**

| Param | Type | Required |
|-------|------|----------|
| `session_id` | UUID v4 | yes |
| `limit` | integer | no |
| `cursor` | string | no |

**Example:** `GET /api/v1/history?session_id=7c9e6679-7425-40de-944b-e07fc1f90ae7`

**Response 200**

```json
{
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "items": [
    {
      "answer_id": "b2c3d4e5-f6a7-8901-bcde-f12345678901",
      "question_text": "What did the sign say?",
      "answer_text": "The sign appears to say EXIT, based on recent camera evidence.",
      "language": "en",
      "uncertainty": {
        "level": "low",
        "reason_code": null,
        "message": "Answer based on recent frames with readable text."
      },
      "evidence_refs": [
        {
          "frame_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
          "captured_at": "2026-11-05T19:30:12Z",
          "relevance_score": 0.87,
          "ocr_snippets": ["EXIT"],
          "detection_labels": ["door"]
        }
      ],
      "created_at": "2026-11-05T19:30:45Z"
    }
  ],
  "next_cursor": null
}
```

---

### 4.5 POST `/api/v1/frames/process`

**Owner:** Member 3 (route). **Processing:** Member 2 pipeline invoked by Member 3.

Internal or test-only: accept a frame for processing (e.g. upload or worker callback). **Must not** be exposed in public demo without authentication.

**Authentication:** **TBD** — e.g. header `X-Internal-Api-Key` from env (Member 3).

**Request body (example)**

```json
{
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "captured_at": "2026-11-05T19:30:12Z",
  "image_base64": "<base64-encoded JPEG — optional transport; TBD>"
}
```

**Response 200**

```json
{
  "frame_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
  "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "evidence": {
    "frame_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
    "session_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "captured_at": "2026-11-05T19:30:12Z",
    "quality_score": 0.82,
    "ocr_lines": [],
    "detections": []
  }
}
```

**Team TBD:** binary upload vs internal worker-only path (no public base64 in production).

---

## 5. Member responsibilities (this contract)

| Area | Owner |
|------|--------|
| HTTP routes, auth for internal routes, VLM orchestration | Member 3 |
| `FrameEvidence` production, DB, CLIP/pgvector, retention | Member 2 |
| STT/TTS, LiveKit client, UI, dashboard consumption | Member 1 |

---

## 6. Open decisions for workshop (not invented here)

| Topic | Options / notes | Owner to confirm |
|-------|-----------------|------------------|
| Second demo language | `fr` vs `ar` | All |
| LiveKit project URL, room naming, token TTL | Cloud vs self-hosted | All + Member 3 |
| `participant_identity` format | See §4.1 | Member 1 + 3 |
| Pagination cursor format | Opaque string vs offset | Member 3 |
| `thumbnail_url` for dashboard | Serve static vs omit v0.1 | Member 1 + 2 |
| Degraded answer when VLM down | OCR-only fallback vs 503 | Member 3 |
| Session retention / delete API | TTL, DELETE route | Member 2 + 3 |
| YOLO label taxonomy | COCO subset vs custom | Member 2 |

---

## 7. Changelog

| Version | Date | Changes |
|---------|------|---------|
| *0.2.0 (proposed)* | 2026-11-10 | **Not yet approved.** Additive endpoints and fields implemented behind flags or as optional fields: `GET /capabilities`, `GET /sessions/{id}/observations`, flag-gated `POST /sessions/{id}/frames` and `POST /sessions/{id}/voice-questions`, LiveKit token 429, redacted logs, no client tracebacks. Details: `docs/api-additions-2026-11.md`, `docs/frame-ingestion-contract.md`. No existing field or status code changed meaning. |
| **0.1.0** | 2026-11-05 | Initial team draft: conventions, shared types (`BoundingBox`, `FrameEvidence`, `EvidenceRef`, `Uncertainty`), planned endpoint request/response examples, LiveKit token shape, open decisions table. Health endpoint aligned with M3-01 implementation. |

---

## 8. Version history note

When the team merges this contract to `develop`, update **Status** from “Draft” to “Approved v0.1.0” and record any changes in §7 before implementation PRs for Week 2 routes.
