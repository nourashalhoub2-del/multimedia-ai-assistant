# API Additions — November 2026 (proposed, implemented, development only)

| Field | Value |
|---|---|
| Status | **Proposed.** Implemented and automated-tested; not yet approved by the team |
| Base | `/api/v1` |
| Auth | Session bearer credentials as in `docs/session-auth-contract.md` |
| Related | Frame upload: `docs/frame-ingestion-contract.md` (D12-B) |

All existing routes keep their contracts. Additions that only fill optional fields: `AnalysisRun.latency_ms`, `AnalysisRun.issue`, `EvidenceProvenance.quality_issues`, `EvidenceProvenance.decoder`.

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
