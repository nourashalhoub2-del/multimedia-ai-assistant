# API Additions — November 2026 (proposed, implemented, development only)

| Field | Value |
|---|---|
| Status | **Proposed.** Implemented and automated-tested; not yet approved by the team |
| Base | `/api/v1` |
| Auth | Session bearer credentials as in `docs/session-auth-contract.md` |
| Related | Frame upload: `docs/frame-ingestion-contract.md` (D12-B) |

All existing routes keep their default contracts. Additions that only fill optional fields: `AnalysisRun.latency_ms`, `AnalysisRun.issue`, `EvidenceProvenance.quality_issues`, `EvidenceProvenance.decoder`.

### T2B.1 current overlay observations (2026-11-26)

`GET /sessions/{session_id}/observations?current=true&limit=1` uses the same
session-scoped, scene-filtered completed evidence as current questions. It can
return completed stages from the ephemeral cache before OCR/embedding/storage
finish. The response schema is unchanged; an expired or pending-only view returns
an empty observations list. Owner/viewer authorization and consent remain
enforced. `current=true` cannot be combined with history filters/cursors or
ascending order (422). Without it, the endpoint remains the existing paginated
history/search API. Both live overlay clients use the current variant and
expire labels by capture time. It does not acknowledge what a phone displayed.

The eight-frame RGB cache keys retained observation versions by BOTH frame ID
and capture timestamp. No current RGB image is paired with another capture's
detections or OCR. A near-duplicate still suppresses additional stored rows;
freshly processed stage snapshots can remain accessible without rewriting old
OCR timestamps.

## 1. `GET /capabilities` (public)

This endpoint reports configuration **states** only. It never returns paths, file names, URLs, keys or session data.

```json
{
  "frame_ingestion_enabled": false,
  "voice_questions_enabled": false,
  "media_streaming_enabled": false,
  "answer_provider": "grounded",
  "answer_languages": ["ar", "en"],
  "decoder":          {"provider": "pillow",    "state": "ready",          "reason": null},
  "object_detection": {"provider": "yolo_onnx", "state": "unavailable",    "reason": "runtime_not_installed"},
  "ocr":              {"provider": "none",      "state": "not_configured", "reason": null},
  "speech_to_text":   {"provider": "none",      "state": "not_configured", "reason": null},
  "text_to_speech":   {"provider": "none",      "state": "not_configured", "reason": null},
  "livekit": {"room_control": "none", "configured": false},
  "vision_metrics": {"counters": {"processed_complete": 3}, "latency": {"decode": {"count": 3, "mean_ms": 4.1, "max_ms": 6.0, "last_ms": 3.9}}, "tracked_sessions": 1},
  "note": "States describe configuration and model loading only. …"
}
```

- `state` values: `not_configured`, `not_loaded`, `ready`, `unavailable`.
- `reason` values: `runtime_not_installed`, `model_files_missing`, `model_load_failed`, `labels_missing`, `device_unavailable`, `language_unavailable`, `timeout`, `runtime_failed`, `invalid_output`, `output_too_large`.
- `ready` does **not** mean that accuracy was evaluated.

## 2. `GET /sessions/{session_id}/observations` (owner or viewer of this session)

This is a full-session search of visual memory. It returns derived evidence only, never images.

| Query | Meaning |
|---|---|
| `label` (repeatable, ≤ 10) | Observations containing any of these detector labels (exact, lowercase) |
| `text` (≤ 100) | Observations whose OCR text contains this substring (case-insensitive; `%` and `_` are literal) |
| `since` / `until` | RFC 3339 with an offset; `since` is inclusive and `until` exclusive |
| `order` | `desc` (default) or `asc` by `(captured_at, observation_id)` |
| `limit` | 1–100 (default 20) |
| `cursor` | Opaque `next_cursor` from the previous page. It is bound to `order`: a malformed or mismatched cursor → **422 `invalid_query`** |

Response: `{session_id, observations: [{observation_id, captured_at, detections[], ocr_lines[], quality_score, quality_issues[], detection: AnalysisRun, ocr: AnalysisRun}], next_cursor}`.

Pagination is keyset-based, so pages stay stable when several observations share a timestamp. Errors: 401 (missing, revoked or ended credential), 403 (other session), 422.

### Effect on `POST /questions`

For history, find and count questions that name an object ("where is the dog?", "when did you see the door?", "how many chairs?"), or history questions with a time window ("in the last 5 minutes", "آخر ٥ دقائق"), the backend adds up to 5 matching observations from the **whole session** to the evidence. These may be older than the 20 most recent frames. They are cited in `evidence_refs` like any other evidence.

New grounded `uncertainty.reason_code` values: `object_not_detected`, `object_not_in_current_view`, `no_history_in_window`, `image_too_dark`, `image_blurry`, `image_overexposed`.

## 3. Retention changes

| Event | Derived visual evidence | Q&A history |
|---|---|---|
| `POST /sessions/{id}/end` | Deleted (idempotent) | Kept (D9) |
| Camera consent withdrawn (`PUT …/consent`, camera true → false) | **Deleted** (`PURGE_EVIDENCE_ON_CAMERA_WITHDRAWAL=true`, default) | Kept |
| Session expiry | Deleted by the cleanup sweep (when frame ingestion is enabled); visual-memory TTL purge | Kept |

## 4. `POST /sessions/{session_id}/voice-questions` (owner; **not mounted** unless `VOICE_QUESTIONS_ENABLED=true`)

The flag is refused outside development/test and with legacy auth. **No client sends audio:** the Android app has no microphone permission.

| Item | Rule |
|---|---|
| Body | 16-bit PCM WAV (`audio/wav`), ≤ 2 MiB, 0.3–30 s, 16/22.05/24/44.1/48 kHz |
| Query | `language` = `en` or `ar`; `speak` (default true); `rate` 0.5–2.0 |
| Consent | `microphone` consent on an active session, checked **before reading the body** and again between recognition, answering and synthesis |
| Limits | Per-session rate limit (`VOICE_RATE_LIMIT_PER_MINUTE`); global concurrency (`VOICE_MAX_CONCURRENT`) → 503 `voice_backpressure` |

Response:

```json
{
  "transcript": "What is in front of me?",
  "transcript_confidence": 0.9,
  "answer": { "…": "QuestionResponse, also stored in history like a typed question" },
  "spoken_text": "… There is not enough reliable evidence to answer.",
  "speech": {"format": "audio/wav", "voice": "en_US-…", "language": "en", "sample_rate": 22050,
             "duration_seconds": 2.4, "bytes": 105884, "audio_base64": "…"},
  "speech_error": null
}
```

- When the answer is not low-uncertainty, `spoken_text` adds the uncertainty message, because a listener cannot see the badge.
- If speech fails, the text answer is still returned with `speech: null` and `speech_error` set to one of `tts_unavailable`, `tts_timeout`, `tts_failed`, `tts_invalid_output` or `consent_withdrawn`.
- Audio is never stored or logged.

| Status | `error` |
|---|---|
| 403 | `consent_required`, `consent_withdrawn` (withdrawn during processing; nothing stored) |
| 413 | `audio_too_large` |
| 415 | `unsupported_media_type` |
| 422 | `audio_*` (format), `empty_speech`, `unintelligible_speech`, `language_mismatch` |
| 429 | `voice_rate_limited` |
| 503 | `stt_unavailable`, `stt_timeout`, `voice_backpressure` |

## 5. `POST /livekit/token`

- New response: **429 `livekit_token_rate_limited`** (per session, `LIVEKIT_TOKEN_RATE_LIMIT_PER_MINUTE`, default 20).
- Only authorised requests count toward the limit.

## 6. Error and log handling (all routes)

- Unhandled errors return `500 {"error": "internal_error"}`. Clients **never** receive tracebacks: Starlette debug mode is always off.
- Uvicorn access logs and application logs replace session UUIDs with `:id`, query values with `<redacted>`, and `vs_…` credentials with `vs_<redacted>` (`ACCESS_LOG_REDACTION=true`).


## 7. Proactive change alerts — bonus B-01 (**PROPOSED, not approved**; added 2026-11-18)

**Not mounted** unless `PROACTIVE_ALERTS_ENABLED=true` (default `false`). Alerts require frame ingestion. Detector warnings can be produced from progressive analyzed frames before OCR/storage completes; completed frames, semantic duplicates and explicit OCR reads also evaluate warnings. Clients poll; there is no push (BONUS-06 polling variant).

### `GET /sessions/{session_id}/alerts?after_seq=0&limit=50` (owner or viewer of this session)

```json
{
  "session_id": "…",
  "enabled": true,
  "alerts": [
    {
      "event_id": "…", "seq": 1, "session_id": "…",
      "timestamp": "2026-11-18T12:00:02Z",
      "alert_type": "new_text",
      "message": "New text visible: Platform 3",
      "frame_id": "…", "confidence": 0.92,
      "dedup_key": "new_text:platform 3",
      "announce": false
    }
  ],
  "next_after_seq": 1
}
```

- `alert_type`: `new_text` (OCR delta), `new_object` (detector label delta), `scene_change` (frame change score; only when no text/object alert fired for that frame).
- `announce`: only `closed_door`, configured sign keywords with OCR text length at least 3 and confidence at least 0.6, and configured obstacle classes with confidence at least 0.6 are spoken by the phone. Other events remain dashboard information.
- Poll with `after_seq` = previous `next_after_seq`. Events are oldest first; at most 200 are kept per session in memory.
- Another session's credential returns `403`; no credential returns `401`.

### `PUT /sessions/{session_id}/alerts/preferences` (owner only)

Body `{"enabled": false}` turns alerts off for this session; a viewer gets `403`. The baseline keeps updating while alerts are off, so switching back on does not replay old changes.

### Policy

| Setting | Default | Meaning |
|---|---|---|
| `ALERT_MIN_CONFIDENCE` | 0.6 | At or above: "New text visible: EXIT" / "New object in view: dog" |
| `ALERT_POSSIBLE_MIN_CONFIDENCE` | 0.35 | Between this and the minimum: "Possibly new text visible: …"; below it, ignored |
| `ALERT_COOLDOWN_SECONDS` | 20 | Same `dedup_key` is silent for this long (flicker and repeats) |
| `ALERT_SCENE_CHANGE_THRESHOLD` | 0.35 | 16×16 thumbnail + histogram change score (0–1) |
| `ALERT_SIGN_KEYWORDS` | EXIT, STOP, … | Comma-separated keywords eligible for announcement, including configured Arabic equivalents |
| `ALERT_OBSTACLE_CLASSES` | person, chair, … | Comma-separated detector classes eligible for announcement |
| `ALERT_DOOR_MIN_CONFIDENCE` | 0.35 (launcher: 0.2) | `door`, `closed door`, `open door`; supersedes the older detector-specific setting |
| `ALERT_DOOR_MIN_AREA` | 0.35 | Door close gate, area only; legacy `ALERT_DOOR_MIN_HEIGHT` is ignored |
| `ALERT_DOOR_INFO_MIN_AREA` | 0.08 | Minimum door area for spoken information below the close gate |
| `ALERT_DOOR_STATE_MIN_MARGIN` | 0.08 | Strict difference between averaged closed/open crop prompt scores |
| `ALERT_DOOR_CALIBRATION_DIR` | unset | Optional external prototype folder; ordinary operation needs no photos |
| `ALERT_WALL_MIN_AREA` | 0.40 | Wall occupancy gate |
| `ALERT_WALL_MIN_CONFIDENCE` | 0.35 | Dedicated wall confidence, independent of general object confidence |
| `ALERT_SIGN_MIN_CONFIDENCE` | 0.5 | Dedicated OCR sign confidence |

Full-mode door events retain `alert_type: "closed_door"` for compatibility;
`value` is `closed door`, `open door` or `door`. Clients use the value and supplied
wording, rather than interpreting the legacy type name as a closure assertion.
Optional additive fields are `severity: "information" | "warning"` (default
warning) and `uncertain: boolean` (default false). Information can have
`announce: true`: it is spoken without warning tone/vibration. Dashboard labels
it “Spoken information”. Medium doors use information; close closed/unsure doors
use warning, and close open doors use information. Information and warning have
separate cooldown keys so an informational event cannot suppress an approach warning.

Existing local OpenCLIP encodes only the detected door crop. Three prompt scores
per state are averaged. Only a difference meeting the strict margin establishes
open/closed; all other results use the generic door description. Detector wording
never establishes state, including when pixels/provider are unavailable. Crop states
are cached for about 3 s per session/box position (IoU ≥0.8). SmolVLM is not involved.
Whole-frame door guessing is no longer used;
the old whole-frame probability/margin settings remain accepted for compatibility.
Crop inference uses the shared inference gate/executor with a 2 s bound; failures
yield unsure. Pixels/crops are ephemeral. Optional local prototype averaging is
documented in `docs/door-state-calibration.md`; it remains unset in the default path.

Generic occupancy cues and spoken object-change alerts are restricted to supported
obstacle labels from the detector vocabulary. Configuration can choose these classes;
electronic devices, reading material, cups/bottles and small fixtures are excluded.

`camera_blocked` is an additional warning type: an empty blurry/dark capture
within 3 s of a genuine large door/wall emits the generic camera description.
Poor frames never renew the per-session memory; teardown removes it. Each warning
type and each canonical sign keyword respects the 20 s cooldown.

Latin sign words of length ≥4 allow one edit, using whole tokens no longer than
keyword+1; short words such as WC require exact tokens. Arabic uses exact tokens
after NFKC normalization and removal of diacritics/tatweel. Only canonical sign
keywords are included in diagnostic logs.

### Local conservative image-occupancy warnings

`PROACTIVE_ALERTS_ENABLED=true` plus `ALERT_PROXIMITY_ONLY=true` selects the local
proximity-only mode (both default off). It emits `alert_type: "proximity"` through
the same authenticated session alert route. The rule requires a successful
detection run, a frame no more than 5 seconds old, confidence at least
`ALERT_MIN_CONFIDENCE` (local demo: 0.6), a configured obstacle label, and a
normalized box area at least 0.40. A large box is only an image-occupancy cue;
messages say “Large chair in camera view. Distance unknown.” No physical distance,
collision prediction, or navigation clearance is inferred.

In this mode, a first large detection can warn immediately. Holding the same
large object does not repeat, even after cooldown. A fresh small/absent detection
re-arms it; `ALERT_COOLDOWN_SECONDS` (local demo: 20 seconds) still suppresses rapid
re-entry. Low-confidence, future-dated, stale, or failed detections do not warn.
Semantic near-duplicates use fresh box geometry and cite the retained observation.
Legacy sign/object-change/CLIP-door alerts are not emitted in this mode.

Flutter polls every 2 seconds while streaming, honors the server enabled flag,
and drops stale proximity events. Eligible fresh boxes turn red. One obstacle
tone and vibration pattern accompany a new event; warning audio is skipped
while an answer/text reading or voice recording is busy. Warning output is not
queued for later interruption. Stop, session expiry and warning-disable cancel
polling/output; an already-delivered native haptic pulse cannot be undone.
The old area-dependent repeating parking-tone path is no longer used by Assist.

- The first frame initializes the generic change baseline; eligible door, wall,
  sign and occupancy warnings can fire immediately.
- Messages only describe evidence. They never judge safety, never say a path is clear and never give directions. OCR text is quoted as read.
- Privacy: no images are kept; only the last 16×16 grayscale signature per session plus the event list. Both are deleted with the session's derived evidence (`DELETE /sessions/{id}`, `POST /sessions/{id}/end`, expiry sweep).
- Evidence: `backend/tests/test_proactive_alerts.py` (static scene → 0 alerts; sign A then B → exactly 1; repeats suppressed; low confidence "Possibly"; cross-session 403; viewer read-only; purge on delete). Not verified with real detector/OCR output or on a phone.
