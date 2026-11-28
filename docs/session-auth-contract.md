# Session-Bound Authentication and Consent — Contract Addendum

| Field | Value |
|-------|-------|
| **Document version** | `0.2.0-proposed` (addendum to `docs/api-contract.md` v0.1.0) |
| **Status** | **Proposed: needs team approval.** Implemented in the backend as described below. |
| **Date** | 2026-11-09 |
| **Owner** | Member 3 (backend) |
| **Consumers** | Flutter mobile (`frontend/mobile_flutter`), React dashboard (`frontend/dashboard`) |

This addendum adds an authorized session and consent lifecycle. It also binds the
existing v0.1 routes to that session. It does **not** add frame ingestion, media
persistence, user accounts, or a production LiveKit runtime.

---

## 1. Audit findings (pre-change)

| # | Severity | Finding |
|---|----------|---------|
| A1 | Critical | `POST /livekit/token` was unauthenticated. Any caller could mint publisher grants for any `session_id`, with a caller-chosen `participant_identity` and **arbitrary `room_name`**. |
| A2 | Critical | `POST /questions`, `GET /frames`, `GET /history` treated a caller-supplied UUID as the only boundary. Knowing a UUID was enough to read or write that session. |
| A3 | High | No consent record existed. Nothing prevented streaming before the user agreed to camera, microphone or streaming. |
| A4 | High | No session lifecycle (creation, expiry, revocation). `POST /questions` created history for any random UUID. |
| A5 | Medium | OpenAPI declared no security scheme. The contract listed `401` as TBD. |
| A6 | Medium | LiveKit token TTL ignored any session lifetime. Publisher grants allowed every track source, microphone included. |
| A7 | Info | `/frames/process` is correctly **not** implemented. It must stay absent until protected ingestion and retention are approved. |

## 2. Design

### 2.1 Principals and roles

There are no user accounts in v0.x. The **session credential is the principal**. Possession of
it proves the caller started or was invited into exactly one session.

| Credential role | Holder | Obtained from | May do |
|-----------------|--------|---------------|--------|
| `owner` | Mobile app (the user) | `POST /sessions` | Ask questions; read frames, history and status; update consent; issue viewer grants; end session; LiveKit **publisher** token |
| `viewer` | Dashboard | `POST /sessions/{id}/viewer-grants` (issued by owner) | Read frames, history and status; LiveKit **viewer** token |

### 2.2 Credentials

- Opaque random bearer token (`vs_` + 256-bit URL-safe random). Sent as `Authorization: Bearer <token>`.
- Returned **once**. The server stores only its SHA-256 hash.
- The owner credential expires with the session (`SESSION_TTL_SECONDS`, default 7200 s).
- A viewer credential expires after `VIEWER_GRANT_TTL_SECONDS` (default 3600 s), and never later than the session.
- `POST /sessions/{id}/end` revokes **all** credentials of the session.
- Not a JWT. It cannot be validated offline and is revocable server-side.

### 2.3 Authorization rule (every session-scoped route)

1. No `Authorization` header → `401 unauthorized`.
2. Header present but malformed, unknown, revoked or expired → `401`.
3. Credential session ≠ the `session_id` in the body, query or path → `403 forbidden`.
4. Role not permitted for the operation → `403 forbidden`.
5. Consent missing for the requested media action → `403 consent_required`.

Auth is evaluated before LiveKit configuration. An unauthenticated caller therefore gets `401`, not `503`.

### 2.4 LiveKit binding

| Property | Rule |
|----------|------|
| Room | Always `assist-{session_id}`, derived by the server |
| Publisher identity | `mobile-{session_id}` |
| Viewer identity | `dashboard-{session_id}-{12 hex of credential_id}` (unique per viewer grant) |
| Role | `owner` → `publisher` only; `viewer` → `viewer` only |
| Consent | Both publisher and viewer tokens require `camera` **and** `live_stream` consent |
| Track sources | Publisher gets `camera`, plus `microphone` only with microphone consent (`can_publish_sources`) |
| TTL | `min(LIVEKIT_TOKEN_TTL_SECONDS, remaining credential lifetime)` |

### 2.5 Backward compatibility

- Paths, request bodies and response bodies of all v0.1 routes are unchanged.
- The only addition is the required `Authorization` header.
- `participant_identity` is now **optional** on `POST /livekit/token`. If sent, it must equal the derived value, as must `room_name`. Otherwise the request fails with `403 identity_not_permitted` or `403 room_not_permitted`.
- `SESSION_AUTH_MODE=legacy` keeps v0.1 unauthenticated behaviour for **questions, frames and history only**, in local development only. It is never a supported client integration target.
  - Default: **`enforced`**.
  - The app **refuses to start** with legacy mode unless **all** of these hold:
    - `APP_ENV` is `development` or `test`;
    - `SESSION_AUTH_LEGACY_ACK=local-development-only-no-auth` is set. This value is deliberately absent from `.env.example`, so copying the example file cannot enable legacy mode.
    - `MEDIA_STREAMING_ENABLED` is not `true`.
  - The same conditions are re-checked on every request (fail closed if settings change).
  - Legacy mode **never issues LiveKit tokens**. An unauthenticated `POST /livekit/token` always returns `401`.
  - A supplied `Authorization` header is always fully validated and enforced. Only an *absent* header is tolerated.

### 2.6 Media streaming gate

- `MEDIA_STREAMING_ENABLED` defaults to `false`. While it is false, an authorized, consented LiveKit request returns `503 streaming_disabled`, after the auth, role, room/identity and consent checks.
- `true` is refused at startup outside `APP_ENV=development|test`, and whenever `SESSION_AUTH_MODE=legacy`. It is intended only for local testing against a self-hosted LiveKit with synthetic participants.
- Production enablement requires D6 (server-side participant removal) and the retention decisions (D9, `docs/session-persistence-retention-plan.md`).
- There is **no frame ingestion route** (`/frames/process` stays absent); a test asserts no write route exists under `/frames`.

### 2.7 Abuse protection for `POST /sessions` (rev 3; defaults provisional, D8)

`POST /sessions` is the only unauthenticated route that creates state. Two layers protect it:

| Layer | Behaviour | Setting (provisional default) |
|-------|-----------|-------------------------------|
| Per-client rate limit | Sliding window keyed by client address. Over the limit → `429 rate_limited` with a `Retry-After` header (seconds) and no session created. Rejected attempts are not counted, so a client recovers once its earlier attempts leave the window. Invalid bodies (422) **do** count. | `SESSION_CREATE_RATE_LIMIT=10` per `SESSION_CREATE_RATE_WINDOW_SECONDS=60` |
| Global active-session cap | Over the cap → `503 session_capacity_reached`. Ended and expired sessions do not count. | `MAX_ACTIVE_SESSIONS=500` |

Limits:
- Limits are per process and reset on restart. Run a single uvicorn worker (sessions are in-memory anyway).
- **Client address and proxies (D14):** the app keys on the ASGI client address and never reads `X-Forwarded-For` itself. However, uvicorn's default `--proxy-headers` rewrites the address from `X-Forwarded-For` for connections from `FORWARDED_ALLOW_IPS` (default `127.0.0.1`). A live test confirmed that local connections could choose their own key that way, while `--no-proxy-headers` removed the bypass. **Required launch configuration:** `--no-proxy-headers` when not behind a proxy; behind a proxy, `--forwarded-allow-ips=<proxy address>` only. Without proxy trust, all clients behind one NAT or proxy share a bucket.
- Authenticated routes are not rate limited (credentials are 256-bit random; brute force is infeasible).

### 2.7.1 Stored-session memory bound (rev 4)

`MAX_STORED_SESSIONS=5000` (provisional; must be ≥ `MAX_ACTIVE_SESSIONS`) bounds **all** stored sessions, including ended and expired ones waiting for cleanup. It closes a gap where create → end loops (the Flutter preview start/stop pattern) grew memory, because ended sessions do not count toward the active cap.

When the bound is reached, already-inactive sessions are evicted early, oldest first, with a `session_purged` audit event. Active sessions are never evicted. If every stored session is active, the response is `503 session_capacity_reached` (existing code; **no contract change**).

### 2.8 Automatic expiration cleanup (rev 3; in-memory only)

- **What it deletes:** a background task deletes expired or ended session **metadata only**: the session record, its consent record and its credential hashes. It **never** deletes frames, history, evidence or media (that purge is D9).
- **When:** a session becomes eligible at `max(expires_at, ended_at) + SESSION_METADATA_RETENTION_SECONDS`.
- **Settings:** `SESSION_CLEANUP_ENABLED=true`, `SESSION_CLEANUP_INTERVAL_SECONDS=300`, `SESSION_CLEANUP_BATCH_LIMIT=500`, `SESSION_METADATA_RETENTION_SECONDS=3600`. **3600 is a provisional in-memory value, not an approved durable retention period (R1).**
- **Audit trail:** content-free audit events (`session_expired`, `session_purged`, …) are kept in a bounded in-memory log (`MAX_AUDIT_EVENTS=10000`; the oldest are dropped). Logs contain counts only.
- **Client-visible effect:** within the retention window, an expired or ended credential returns a specific code (`session_expired` / `credential_expired`). After purge it returns the generic `401 unauthorized`. **Clients must treat every 401 the same way: drop the credential and start a new session.** Early capacity eviction (§2.7.1) has the same effect.

### 2.9 LiveKit room-control seam (rev 4; D6 preparation)

- **Triggers:** `POST /sessions/{id}/end`, and `PUT /sessions/{id}/consent` whenever any of `camera`, `microphone` or `live_stream` changes from true to false. Either one calls `RoomController.close_room("assist-{session_id}")`. The intended real implementation is LiveKit `RoomService.DeleteRoom`, which disconnects every participant.
- **Default:** `NoLiveKitRoomController` makes **no network call**. That is safe only while `MEDIA_STREAMING_ENABLED=false`, because no tokens are issued, so nobody can be connected. With streaming enabled (dev only), the app logs a startup warning.
- **Failures:** a controller failure is logged without content and does **not** fail the request; the session/consent change is already committed. A real controller needs retries (e.g. an outbox).
- **D6 remains open:** no real LiveKit call exists or has been verified.

## 3. Endpoints for Codex

Base: `/api/v1`. All errors use the existing `ErrorResponse` shape. Every `401` carries `WWW-Authenticate: Bearer`.

### 3.1 `POST /sessions` — start session and record consent (no auth)

Request (`extra` fields rejected; every flag defaults to `false`):

```json
{
  "consent": {
    "policy_version": "2026-11-draft",
    "camera": true,
    "microphone": true,
    "live_stream": true,
    "media_persistence": false
  }
}
```

`media_persistence: true` → `422 validation_error`. Broad media persistence remains
unavailable. Phase 7D adds a separate optional `image_storage: false` flag for
explicit, revocable consent to selected anonymized stills only. Omission means
false, including when replacing consent. See [the Phase 7D contract and privacy
limits](phase7d-private-image-storage-2026-11-28.md). Camera consent alone never
authorizes image storage. Existing consent flags and live-analysis behavior are
unchanged.

Phase 7D.3: `GET /sessions/{session_id}/observations/{observation_id}/image`
allows an authenticated owner or owner-issued viewer of **that same session**.
It returns only the existing anonymized JPEG, with `Cache-Control: no-store,
private`; disabled, missing, expired or unconsented images return 404. The same
path's `DELETE` remains owner-only. Dashboard viewing does not grant storage
consent, extend retention or expose originals/public image URLs.

Response `201`:

```json
{
  "session": {
    "session_id": "3f0c…-4…",
    "status": "active",
    "room_name": "assist-3f0c…",
    "created_at": "2026-11-09T10:00:00Z",
    "expires_at": "2026-11-09T12:00:00Z",
    "ended_at": null,
    "consent": {
      "policy_version": "2026-11-draft",
      "camera": true, "microphone": true, "live_stream": true,
      "media_persistence": false,
      "recorded_at": "2026-11-09T10:00:00Z"
    }
  },
  "credential": {
    "access_token": "vs_…",
    "token_type": "bearer",
    "role": "owner",
    "credential_id": "…",
    "expires_at": "2026-11-09T12:00:00Z"
  }
}
```

**`session_id` is now server-generated.** Clients must not generate it.

### 3.2 `GET /sessions/{session_id}` — owner or viewer → `200 SessionResponse`

### 3.3 `PUT /sessions/{session_id}/consent` — owner only

Body: the same `consent` object, which fully replaces the old one. Response: `200 SessionResponse`.
Withdrawing `camera` or `live_stream` blocks **new** LiveKit tokens immediately (see open item D6 for already-issued tokens).

### 3.4 `POST /sessions/{session_id}/viewer-grants` — owner only

Response `201`: `{ "session_id": "…", "credential": { …role: "viewer"… } }`.
Limit is `MAX_VIEWER_GRANTS_PER_SESSION` (default 3). Beyond it → `409 viewer_grant_limit`.

### 3.5 `POST /sessions/{session_id}/end` — owner only

Response: `200 SessionResponse` with `status: "ended"`. Every credential of the session then returns `401`.

### 3.6 Existing routes (now session-bound)

| Route | Allowed roles | Notes |
|-------|---------------|-------|
| `POST /questions` | owner | `body.session_id` must equal the credential session |
| `GET /frames?session_id=` | owner, viewer | |
| `GET /history?session_id=` | owner, viewer | |
| `POST /livekit/token` | owner → `publisher`; viewer → `viewer` | Body `{ "session_id", "role" }`; omit `participant_identity` and `room_name` |

### 3.7 Error codes

| HTTP | `error` | Meaning |
|------|---------|---------|
| 401 | `unauthorized` | Missing, malformed, unknown or revoked credential |
| 401 | `session_expired` / `credential_expired` / `session_ended` | Lifetime over; start a new session or request a new viewer grant |
| 403 | `forbidden` | Wrong session or role |
| 403 | `consent_required` | Camera and live-stream consent missing |
| 403 | `room_not_permitted` / `identity_not_permitted` | Caller tried to choose a LiveKit room or identity |
| 409 | `viewer_grant_limit` | Too many viewer grants |
| 429 | `rate_limited` | `POST /sessions` attempts over the per-client limit; wait `Retry-After` seconds (do not retry immediately) |
| 503 | `session_capacity_reached` | Server is at its active-session cap; show "service busy", retry later with backoff |
| 503 | `streaming_disabled` | Server has media streaming turned off; show "live streaming unavailable", do not retry in a loop |
| 503 | `service_unavailable` | LiveKit not configured |
| 422 | `validation_error` | Includes `media_persistence: true` and unknown consent fields |

## 4. Client integration requirements (Codex)

**Flutter (owner):**

1. Show the consent screen **before** any camera, microphone or stream action. Send the flags the user actually chose, and the `policy_version` of the text shown.
2. Call `POST /sessions`. Keep `access_token` **in memory only**, or in platform secure storage (Keychain/Keystore) if it must survive app backgrounding. Never log it. Never store it in shared preferences or plaintext.
3. Send `Authorization: Bearer <access_token>` on questions, history, frames, consent and LiveKit token calls.
4. Request a LiveKit token with `{ "session_id", "role": "publisher" }`. Join `room_name` at `livekit_url` from the response. Publish only the sources granted.
5. On consent withdrawal, call `PUT /consent` **and** stop local tracks/disconnect from LiveKit immediately (client-side enforcement is required; see D6).
6. On `401 session_expired`/`session_ended`, drop the credential and return to the consent/start flow. On `403 consent_required`, route to the consent screen.
7. Call `POST /sessions/{id}/end` when the user stops the assistant.
8. Do not treat any answer as a navigation-safety statement (unchanged rule).

**Dashboard (viewer):**

1. The dashboard can never create sessions or obtain owner credentials. It needs a viewer credential. How that credential travels from the phone to the dashboard is open decision D2. Until decided, use manual paste in development only.
2. Read-only: `GET /sessions/{id}`, `/frames`, `/history`, and `POST /livekit/token` with `role: "viewer"`.
3. Hold the token in memory. Do not put it in URLs, `localStorage` or logs.
4. On `401 credential_expired`, show an "access expired" state.

**CORS:** credentials are sent as a header, not cookies. Add the dashboard origin to `CORS_ORIGINS`.

### 4.1 Frontend changes requiring integration and approval

| # | Change vs v0.1 draft | Affects | Breaking? | Needs approval |
|---|----------------------|---------|-----------|----------------|
| F1 | Server creates `session_id` via `POST /sessions`; clients must not generate it | Flutter | Yes (for any client generating UUIDs) | D3 |
| F2 | `Authorization: Bearer` required on questions/frames/history/LiveKit/session routes | Flutter, dashboard | Yes | D1 |
| F3 | Consent screen + consent payload (`policy_version`, per-media flags) before session start | Flutter | New flow | D5 (consent text) |
| F4 | `participant_identity` / `room_name` no longer client-chosen; omit them | Flutter, dashboard | No (optional now) | D1 |
| F5 | Dashboard access only through owner-issued viewer credential | Dashboard | New flow | D2 (pairing transport) |
| F6 | New error codes: `session_expired`, `credential_expired`, `session_ended`, `consent_required`, `room_not_permitted`, `identity_not_permitted`, `viewer_grant_limit`, `streaming_disabled` | Flutter, dashboard | Additive | D1 |
| F7 | LiveKit streaming returns `503 streaming_disabled` until enabled; build UI for that state | Flutter, dashboard | Additive | D6 |
| F8 | Consent withdrawal must stop local tracks client-side immediately | Flutter | New behaviour | D6 |
| F9 | Sessions are in-memory until persistence lands: a backend restart invalidates all credentials (handle as `401`) | Flutter, dashboard | Behavioural | D7 |

| F10 | `POST /sessions` may return `429 rate_limited` + `Retry-After`; honour it, with no automatic retry loop | Flutter | Additive | D8 |
| F11 | `POST /sessions` may return `503 session_capacity_reached` | Flutter | Additive | D8 |
| F12 | After cleanup, expired or ended credentials return generic `401 unauthorized` instead of `session_expired`; handle all 401s identically | Flutter, dashboard | Behavioural | D15 |

### 4.2 Flutter conformance review (rev 4, read-only)

`frontend/mobile_flutter/lib/session/owner_session.dart` was compared with the backend. `backend/tests/test_flutter_contract_conformance.py` replays its exact requests against the backend (13 tests passing).

| Item | Result |
|------|--------|
| `POST sessions` body `{"consent": {policy_version, camera, microphone, live_stream, media_persistence:false}}`, no auth header, expects 201 | **Match** |
| Response fields read: `session.session_id`, `credential.access_token`, `role == "owner"`, `token_type == "bearer"`, `expires_at` | **Match**. `expires_at` is emitted as `2026-11-09T23:12:30.363244Z`, which Dart `DateTime.parse` accepts. |
| `PUT sessions/{id}/consent` (top-level consent object) + Bearer, expects 200 | **Match** |
| `POST sessions/{id}/end` with body `{}` + Bearer, expects 200 | **Match**. The body is ignored; all credentials are revoked. |
| Teardown: PUT all-false consent, then POST end; errors swallowed | **Match**. After expiry both return 401. |
| Every 401 → credential loss | **Match** with F12 (expiry, cleanup, eviction and restart all give 401) |
| 403 → distinct forbidden state | **Match**. Flutter does not separate `consent_required` from `forbidden`; this is harmless now because Flutter makes no LiveKit calls, but it is needed before LiveKit integration (O2). |
| 429 → `Retry-After` integer seconds, no auto-retry | **Match** (header is digits only) |
| 503 `session_capacity_reached` → capacity state; other 5xx → unavailable | **Match** (also covers `streaming_disabled`) |
| Base URL | `VIEWSENSE_API_BASE_URL` must include `/api/v1` (e.g. `http://192.168.x.y:8000/api/v1`) |

**No blocking mismatches.** Observations for Codex and the team:
- **O1 / D18:** a local preview depends on the backend and the rate limit.
- **O2:** handle `403 consent_required` once LiveKit is integrated.
- **O3:** if a create response is lost (timeout), the session stays orphaned and active until expiry or cleanup.
- **O4 / D19:** device testing needs the backend reachable on the LAN (`--host 0.0.0.0` or the LAN IP), and the token then travels in cleartext HTTP. Use that for development only.
- **O5:** the teardown's PUT-all-false before end is redundant (end revokes everything) but harmless. With §2.9 it triggers two idempotent room closes.

Clients may develop against this proposed contract now. **No client should be released against it, or used with real users or media, until D1–D3 and D5–D7 are approved.**

## 5. Decisions requiring team approval

| ID | Decision | Current implementation / proposal |
|----|----------|-----------------------------------|
| D1 | Adopt session-capability bearer auth (no user accounts) for v0.x | Implemented; proposed |
| D2 | How a viewer credential reaches the dashboard (QR code, short pairing code, manual copy) | Not implemented; propose a short-lived pairing code exchanged for a viewer credential |
| D3 | `session_id` becomes server-generated (contract §1.3 previously allowed mobile generation) | Implemented |
| D4 | Default TTLs: session 2 h, viewer 1 h, LiveKit ≤ 15–60 min | Configurable; defaults proposed |
| D5 | Consent `policy_version` values and the consent text itself (privacy/ethics owner) | Recorded as provided; not validated against a server list |
| D6 | Server-side LiveKit kick on consent withdrawal or session end (`RoomService.RemoveParticipant`) | **Not implemented.** Needs the self-hosted LiveKit runtime. Until then, already-issued LiveKit tokens stay valid until their TTL. |
| D7 | Session/consent persistence in PostgreSQL (currently in-memory; lost on restart) | Pending DB schema (Member 2) |
| D8 | Rate limiting `POST /sessions` (unauthenticated creation endpoint) | *rev 3:* implemented in-process (§2.7) with provisional defaults 10/60 s and 500 active sessions. Approve the values, or replace with a reverse-proxy limit for multi-worker deployments. |
| D9 | Should ending a session purge its in-memory frames/history? | Not implemented; part of the retention policy (Member 2 + 3) |
| D10 | Can a viewer hear audio (subscribe to microphone track)? | Viewers currently can subscribe to all tracks |
| D11 | Retire `SESSION_AUTH_MODE=legacy` once clients migrate | Proposed: remove at contract v0.3. Already hardened: explicit ack, local-only, never covers LiveKit. |
| D13 | Production enablement of `MEDIA_STREAMING_ENABLED` | Refused by code outside development/test until D6 and the retention decisions are complete |
| D14 | Proxy trust for client addresses: launch with `--no-proxy-headers`, or `--forwarded-allow-ips` limited to the real reverse proxy | Documented launch requirement; not enforceable inside the app |
| D15 | In-memory cleanup defaults (enabled, every 300 s, retention 3600 s) and the bounded audit log (10 000 events) | Implemented with provisional defaults; all configurable |
| D16 | Credential refresh. `docs/status/frontend-status.md` lists refresh as a frontend requirement; this contract has **no refresh endpoint**: when a session expires, the owner starts a new session and re-confirms consent. Options: keep as-is, or add `POST /sessions/{id}/refresh`, which would extend `expires_at` and rotate credentials | Not implemented; needs a team decision with Codex/Member 1 |
| D17 | Consent-withdrawal scope. Withdrawing camera, microphone or live-stream consent currently blocks new LiveKit tokens and closes the room (§2.9), but does **not** revoke credentials. The owner and existing viewers keep read access to session status, frame metadata and Q&A history until the session ends. Should withdrawal also revoke viewer credentials or block reads? | Current behaviour pinned by a test; needs a team/privacy decision |
| D18 | The Flutter local-only preview creates a backend session before touching the camera. The preview therefore needs the backend to be reachable, and each start/stop counts against the `POST /sessions` limit (the 11th start per minute per address or carrier NAT → 429). Should a local-only preview require a server session? | Frontend + team decision; backend works either way |
| D19 | Transport security: bearer credentials travel over cleartext HTTP in LAN development (Flutter debug permits cleartext). Any non-local deployment must use HTTPS/TLS termination. | Documented requirement; not enforced by the backend |
| D12 | `/frames/process` protected ingestion design (worker-only vs authenticated upload) | Still absent by design |

## 6. Changelog

| Version | Date | Changes |
|---------|------|---------|
| 0.2.0-proposed | 2026-11-09 | Initial session/consent/credential contract; session binding of v0.1 routes |
| 0.2.0-proposed (rev 4) | 2026-11-09 | Stored-session bound with inactive-first eviction (§2.7.1); LiveKit room-control seam (§2.9); Flutter conformance review §4.2; D17–D19. No change to request/response shapes. |
| 0.2.0-proposed (rev 3) | 2026-11-09 | `POST /sessions` rate limit (429 + Retry-After) and active-session cap (503 `session_capacity_reached`); automatic in-memory metadata cleanup; F10–F12; D14, D15; D8 updated |
| 0.2.0-proposed (rev 2) | 2026-11-09 | Legacy mode needs explicit ack and never issues LiveKit tokens. Added `MEDIA_STREAMING_ENABLED` gate (`503 streaming_disabled`), frontend change table §4.1, D13 |

## 7. Non-goals of this increment

No frame ingestion, media storage, user accounts, face recognition, or real LiveKit runtime. No change to Flutter, dashboard or Expo code.
