# LiveKit Room Control (server-side participant disconnection)

| Field | Value |
|-------|-------|
| **Status** | **Implemented in code; NOT verified against a real LiveKit server.** Room revocation must not be described as working until §7 passes on a self-hosted server. |
| **Date** | 2026-11-09 |
| **Owner** | Member 3 (backend) |
| **Decision** | D6 in `docs/session-auth-contract.md` (still open) |
| **Streaming** | `MEDIA_STREAMING_ENABLED=false` (unchanged default). No token is issued while it is false. |

## 1. Problem

LiveKit access tokens are JWTs and cannot be revoked. A participant who is already connected also stays connected after their token expires. Ending a session or withdrawing consent on the backend therefore does **not** disconnect anyone by itself. The backend must tell the LiveKit server.

## 2. Design

| Trigger (existing routes, unchanged shapes) | Action |
|---|---|
| `POST /sessions/{id}/end` (owner) | `close_room(<current generation room>, reason="session_ended")` |
| `PUT /sessions/{id}/consent` (owner), when `camera`, `microphone` or `live_stream` changes true → false | The generation advances; `close_room(<previous room>, reason="consent_withdrawn")` |
| `POST /livekit/token`, after every auth, role, room/identity, consent and `MEDIA_STREAMING_ENABLED` gate | `ensure_room(<current room>)`, then re-check the room is still current, then return the token |

Room names: `assist-{id}` (generation 0) or `assist-{id}-g{n}` (see `docs/livekit-room-generation-design.md`).

- **close_room** = LiveKit `RoomService.DeleteRoom`, which disconnects every participant. `NOT_FOUND` counts as success, because no room means nobody is connected.
- **ensure_room** = `RoomService.CreateRoom(max_participants = 1 + MAX_VIEWER_GRANTS_PER_SESSION, empty_timeout = 300)`. `ALREADY_EXISTS` counts as success.
- **Why ensure_room:** LiveKit auto-creates rooms on join by default, which would let a still-valid old token **rejoin** a deleted room. The server must run with `room.auto_create: false`, with the backend creating the room only when it issues a token after all gates pass.
- **Re-opening (rev 2026-11-10):** every room passed to `close_room` is **retired** (a tombstone set *before* the network call), whatever the outcome: success, failure, a later successful retry, or a pending entry dropped on overflow. `ensure_room` refuses a retired room with `room_retired` and makes no network call. Tombstones are bounded (`max_retired`, default 10 000; evictions counted in `dropped_retired`). A pending close still blocks as a second check.
- **Race guard (G8):** the token route reads consent and room in one atomic `media_snapshot()`. After `ensure_room` it re-checks; if a withdrawal or end committed in between, it closes the room again and withholds the token (`503`, or `401` if ended).

### Session isolation

- Only names matching `^assist-<lowercase uuid4>(-g<n>)?$` are accepted. Anything else is rejected with `invalid_room` **before** any network call.
- Room names come from the server-side registry, never from request input. Owner role and session binding are enforced before the controller is reached, so other sessions and viewers get 403.

### Failure handling

| Outcome | Classification | Behaviour |
|---|---|---|
| Success / `NOT_FOUND` (delete) / `ALREADY_EXISTS` (create) | success | — |
| Timeout (`LIVEKIT_ROOM_CONTROL_TIMEOUT_SECONDS`, default 5 s; asyncio `wait_for` plus the aiohttp total timeout) | `timeout`, retryable | queued |
| Twirp `unavailable`/`internal`/other, network errors | `unavailable`, retryable | queued |
| Non-JSON error body (e.g. proxy 502) | `bad_response`, retryable | queued |
| Twirp `unauthenticated` / `permission_denied` | `unauthenticated`, not retryable | queued and logged as a config error (an operator fix plus retry must still disconnect people) |
| Called from a running event loop | `event_loop` | fails fast and is queued (never blocks the loop) |
| Invalid room name | `invalid_room` | rejected; not queued; no network call |

- **No undo:** a close failure never fails the HTTP request. The session end or consent change is already committed, and failing it would make the client believe consent was not withdrawn.
- **Retry queue:** at most `LIVEKIT_ROOM_CONTROL_MAX_PENDING` rooms (default 1000; the oldest are dropped and counted). `RoomClosureRetryWorker` retries every `LIVEKIT_ROOM_CONTROL_RETRY_INTERVAL_SECONDS` (default 30). There is no attempt cap, because connected participants stay connected until the close succeeds.
- **Logging:** failure kinds and counts only. Room names, server messages and tracebacks are never logged, because they embed session IDs.
- **Latency:** `/end` and `PUT /consent` wait at most the timeout (5 s) for the first attempt. Flutter's transport timeout is 12 s.

## 3. Configuration

| Setting | Default | Notes |
|---|---|---|
| `LIVEKIT_ROOM_CONTROL` | `none` | `none` = `NoLiveKitRoomController`, no network calls. `livekit` = real controller: refused outside `APP_ENV=development/test`, and requires `LIVEKIT_URL`/`LIVEKIT_API_KEY`/`LIVEKIT_API_SECRET` |
| `LIVEKIT_ROOM_CONTROL_TIMEOUT_SECONDS` | 5.0 | 0.5–30 |
| `LIVEKIT_ROOM_CONTROL_RETRY_INTERVAL_SECONDS` | 30 | 5–600 |
| `LIVEKIT_ROOM_CONTROL_MAX_PENDING` | 1000 | 10–100 000 |

No new dependency: the adapter uses the already-installed `livekit-api` 0.8.2 (aiohttp) and imports it lazily, so the default path loads no network client.

## 4. Files

- `backend/app/services/livekit/room_control.py`: controllers, adapter port, `LiveKitApiRoomService` adapter, classification, retry queue and worker
- `backend/app/services/livekit/room_control_factory.py`: selection and startup guards
- `backend/app/api/v1/livekit.py`: `ensure_room` after all gates; failure → `503 service_unavailable`
- `backend/app/api/v1/sessions.py`: close on end and on withdrawal (previous increment)
- `backend/app/main.py`: factory and the retry worker lifespan
- `backend/tests/test_livekit_room_control.py`: 42 fake-based tests
- `backend/tests/test_livekit_room_reopen_guards.py`: 18 fake-based tests (tombstones and the race guard)
- `backend/tests/integration/test_livekit_real_server.py`: 11 real-server tests, **skipped until approved** (`docs/livekit-real-server-test-plan.md`)

## 5. Frontend contract impact (coordinate with Codex)

- **No request or response shape changes.**
- With a real controller **and** streaming enabled, `POST /livekit/token` can now return `503 service_unavailable` when the room cannot be created or a close is pending. That code is already documented, and Flutter maps other 5xx responses to "unavailable".
- After a close, a connected client is disconnected by LiveKit. It must request a **new** token (which reflects current consent) instead of reconnecting with the old one. This is F15 in `docs/livekit-contract-change-proposal.md` (proposed; the shared contract was not edited).

## 6. Remaining security gaps

| ID | Gap | Proposal |
|---|---|---|
| G1 / D6 | Never run against a real LiveKit server | §7 verification on a self-hosted server |
| G2 / D20 | *Addressed in backend by per-consent-generation rooms (`docs/livekit-room-generation-design.md`); not verified on a real server.* Original gap — **old-token rejoin after re-grant:** after a withdrawal, re-granting consent re-creates the room, and a pre-withdrawal token that is still within its TTL (default `LIVEKIT_TOKEN_TTL_SECONDS=3600`) could rejoin with its old grants (e.g. the microphone source) | Short LiveKit token TTL (e.g. 300 s) — decision D20, affects client refresh cadence |
| G3 / D21 | Same root cause as G2 | *Implemented* as `assist-{id}-g{n}` (generation 0 unchanged). The contract §2.4 wording change is **proposed** for Codex/team approval (generation design §4) |
| G4 | Retry queue is in-memory: a backend restart loses pending closes | Persist pending closes (with PostgreSQL), or rely on LiveKit `empty_timeout` plus a short TTL |
| G5 | `auto_create: false` is a LiveKit **server** setting the backend cannot verify | Deployment checklist plus a startup self-check against the server (future) |
| G6 | Per-request client construction (one aiohttp session per call) | Acceptable at demo scale; pool later if needed |
| G7 | A withdrawn microphone closes the whole room (coarse) | Optional later: `mute_published_track` / `remove_participant` for finer control |
| G8 | *Fixed 2026-11-10 (fakes only).* The token route read consent and room separately, so a concurrent withdrawal or end could produce a token with stale grants or re-create a closed room | Atomic snapshot plus post-`ensure_room` re-check; retired-room tombstones |

## 7. Verification required before claiming room revocation works

Run on a **self-hosted** LiveKit server, after approval (no Docker started, no image pulled). These checks are automated in `backend/tests/integration/` (mapping in `docs/livekit-real-server-test-plan.md` §4):

1. Server config: `room.auto_create: false`; API key and secret only in an untracked `.env`.
2. Test participants (synthetic, e.g. the LiveKit CLI load tester) join `assist-{id}` with backend-issued tokens. **No real camera or user media.**
3. `POST /sessions/{id}/end` → all participants are disconnected within the timeout; `list_rooms` no longer shows the room.
4. Withdraw `live_stream` → disconnected; re-grant → a new token joins. Check whether an old token can rejoin (G2).
5. Stop the LiveKit server → `/end` still returns 200 and the close is queued; restart the server → the retry worker closes the room.
6. Wrong API secret → `unauthenticated` is queued and logged without the room name.
7. Two concurrent sessions → closing one never affects the other.
8. Old-token rejoin checks 8–10 in `docs/livekit-room-generation-design.md` §7.

## 8. Infrastructure requirements

- **Server:** a self-hosted LiveKit server (e.g. the `livekit/livekit-server` container, image and tag to be approved) bound to `127.0.0.1` or the LAN for device tests, with a TURN/UDP port plan.
- **Configuration and credentials:** `room.auto_create: false` in the server config. A dev API key/secret pair in an untracked `.env`.
- **Disk:** roughly 0.1–0.2 GB for the server image (estimate; confirm on pull). No media is stored: recording/egress is not configured.
- **Approvals:** the user must approve before Docker is started or any image is downloaded.
