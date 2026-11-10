# Contract Change Proposal: Per-Consent-Generation LiveKit Rooms (D21, F13–F17)

| Field | Value |
|-------|-------|
| **Status** | **PROPOSED.** Accepted for continued development evaluation only. It is **not** an approved team contract and has **not** been verified against a real LiveKit server. |
| **Date** | 2026-11-10 |
| **Author** | Member 3 (backend) |
| **Needs approval from** | Codex (Flutter, dashboard) and the team |
| **Shared files edited** | **None.** `docs/session-auth-contract.md` and `docs/api-contract.md` are unchanged. §3 lists the exact edits to apply once this is approved. |
| **Background** | `docs/livekit-room-generation-design.md` (design), `docs/livekit-room-control-design.md` (close/create), `docs/livekit-real-server-test-plan.md` (verification) |

## 1. Decision requested

**D21. Adopt per-consent-generation room names.**

- A session starts in room `assist-{session_id}` (generation 0).
- Each withdrawal of `camera`, `microphone` or `live_stream` (true → false) moves it to `assist-{session_id}-g{n}`.
- The previous room is closed.
- A LiveKit token's room grant names one generation, so a token issued before a withdrawal can never join a later room.

**Unchanged:** no request or response field is added, removed or retyped. Only the *value* of the existing `room_name` field changes, and only after a withdrawal. Streaming stays disabled (`MEDIA_STREAMING_ENABLED=false`).

## 2. Client-facing changes (F13–F17)

The current Flutter and dashboard code makes no LiveKit calls and reads no `room_name` (checked in `frontend/mobile_flutter/lib` and `frontend/dashboard/src` on 2026-11-10), so **nothing has to change in the existing implementations now**. These rules bind future LiveKit client work.

| # | Change | Who | Breaking? |
|---|---|---|---|
| F13 | `room_name` in `SessionResponse` is `assist-{id}` until the first media withdrawal, then `assist-{id}-g{n}`. Treat it as an opaque string. Never parse it or derive it. | Flutter, dashboard | No |
| F14 | `POST /livekit/token` returns the **current** generation in `room_name`, and the JWT grant names the same room. Join exactly that value. Never use a cached or derived one. | Flutter, dashboard | No (no client uses it yet) |
| F15 | After **any** LiveKit disconnect, request a **new** token instead of reconnecting with the old one. The room may have changed, or consent may now be missing (`403 consent_required`). | Flutter, dashboard | New behaviour |
| F16 | Sending a `room_name` other than the current generation gives `403 room_not_permitted`. Omitting `room_name` is recommended. | Flutter, dashboard | No |
| F17 | `POST /livekit/token` can return `503 service_unavailable` when consent changes **while** the token is being issued. The backend withholds the token and closes the room it just created. Handle it like any other 503: request a new token later. Do not retry automatically in a tight loop. | Flutter, dashboard | No (503 is already documented) |

## 3. Exact documentation corrections (apply after approval, with Codex)

### 3.1 `docs/session-auth-contract.md` (shared)

| Line (as of rev 4) | Current text | Replace with |
|---|---|---|
| 64 (§2.4 table) | `Room \| Always assist-{session_id}, derived by the server` | `Room \| assist-{session_id} for consent generation 0, then assist-{session_id}-g{n} after the n-th media-consent withdrawal. Always derived by the server. Clients must join the room_name returned by POST /livekit/token and must request a new token after any disconnect.` |
| 76 | "…it must equal the derived value, as must `room_name`." | "…it must equal the derived value. `room_name`, if sent, must equal the **current generation** room." |
| 124 (§2.9) | "Either one calls `RoomController.close_room("assist-{session_id}")`." | "Session end closes the **current** generation room. A media withdrawal advances the generation and closes the **previous** room. A room that was closed is never re-created by the backend." |
| 127 (§2.9) | "D6 remains open: no real LiveKit call exists or has been verified." | "D6 remains open: a real `RoomService` controller exists (`LIVEKIT_ROOM_CONTROL=livekit`, development/test only), but it has **not** been verified against a real LiveKit server." |
| 186 | "…(see open item D6 for already-issued tokens)." | "Tokens issued earlier stay bound to the retired room and cannot join the new one (D21). Participants already connected are disconnected only once the room close succeeds (D6, unverified)." |
| 229 (step 4) | "Join `room_name` at `livekit_url` from the response." | Add: "Never cache `room_name`. After any disconnect, request a new token (F15)." |
| 251–260 (F table) | ends at F12 | Append rows F13–F17 from §2 above. |
| 297 (D6 row) | "**Not implemented.**… (`RoomService.RemoveParticipant`)" | "Implemented as `RoomService.DeleteRoom` on end and withdrawal, with a retry queue and `ensure_room` before token issue. **Not verified on a real server.**" |
| D table | no D20/D21 rows | Add D20 (token TTL: 3600 s now, 300 s proposed once clients refresh tokens) and D21 (this proposal). Add C1 (`room.auto_create: false` is **required** in the deployment checklist). |
| 317 (changelog) | rev 4 is latest | Add rev 5: "Per-consent-generation rooms (D21, F13–F17). No request/response shape change." |

### 3.2 `docs/api-contract.md` (v0.1.0 draft, shared)

| Line | Current text | Replace with |
|---|---|---|
| 263 | `room_name` … "**derivation rule TBD** (e.g. `assist-{session_id}`)" | "Optional; must equal the current generation room if sent. Derivation: see `docs/session-auth-contract.md` §2.4." |
| 289 (example) | `"room_name": "assist-7c9e…"` | Keep it; add "(generation 0; becomes `…-g1` after a withdrawal)". |
| 295 | "whether `room_name` is always derived from `session_id`" | "Decided: always server-derived (D21). TTL is D20." |

**Out of scope but found:** line 262 still marks `participant_identity` as *required*. The session-auth contract (line 76) made it optional. Reconcile this in the same revision.

### 3.3 Backend-owned docs (corrected in this increment)

- `docs/livekit-room-control-design.md`:
  - generation-aware names and the room-name regex;
  - retired-room tombstones replace "pending only";
  - the F13 numbering clash, renamed to F15;
  - the race guard (G8).
- `docs/livekit-room-generation-design.md`: "never re-created" now holds for every retired room, not only those with a pending close.

## 4. Backend guarantee checked: a failed close cannot re-enable an old room

| Path | Before this increment | Now |
|---|---|---|
| Close fails, then the retry succeeds | The room left the pending queue, so `ensure_room` **would have re-created it** if asked | Room is tombstoned as `room_retired`; `ensure_room` refuses it before any network call |
| Close fails and the pending queue overflows (oldest entry dropped) | Same: no record left | Tombstone kept (separate bound, default 10 000) |
| Close fails for any reason (timeout, 5xx, bad JSON, wrong secret) | Blocked only while pending | Retired before the network call is made |
| **Race:** withdrawal or end commits between the token route's consent read and `ensure_room` | The route read consent and room in **two** lock acquisitions. It could issue a new-generation token with pre-withdrawal grants, or re-create a just-closed room. | One atomic `media_snapshot()`, then a re-check after `ensure_room`. On mismatch, the backend closes the room again and withholds the token (503, or 401 if the session ended). |

**Why the backend never asked to re-create a retired room in normal flow:** the route only ever ensures the *current* generation, generations only increase, and session end is terminal. The gaps above came from failure and race paths.

**Evidence:** `backend/tests/test_livekit_room_reopen_guards.py` (18 tests, fakes only). Mutation check: with the route re-check removed, 4 tests fail; with the tombstone check removed, 3 tests fail.

## 5. Remaining risks (honest status)

| Area | Risk | Mitigation now | Still needed |
|---|---|---|---|
| **Active participants** | A participant who is already connected stays connected until `DeleteRoom` succeeds. If LiveKit is unreachable, that lasts until a retry succeeds (every 30 s), and the retry queue is in memory, so it is lost on backend restart (G4). | Retry worker, with no attempt cap; client-side track stop (F8) | Real-server proof that DeleteRoom disconnects (test plan B1/B2); persist pending closes with PostgreSQL, or a short TTL plus `empty_timeout` |
| **Old tokens** | JWTs cannot be revoked. An old token is valid until `exp` (default 3600 s) plus the server's clock-skew leeway (unmeasured; the SDK verifier default is 60 s). It is bound to its retired room. | Generation rooms; tombstones; `auto_create: false` (C1) | Measure the leeway (A9); decide D20 (300 s TTL once clients refresh tokens) |
| **Viewer grants** | Withdrawal blocks viewers only until re-grant. A viewer with a valid **backend** credential gets a new-generation token afterwards (D17). Viewer backend credentials are not revoked by withdrawal. | Old viewer *LiveKit* tokens cannot reach the new room | Team/privacy decision D17 |
| **Auto-creation** | With `room.auto_create: true` (LiveKit's default), an old token can re-create its retired room. That room is empty (the owner's current stream is elsewhere), but it is still a room the backend did not create. The backend cannot see this setting. | Config template `backend/tests/integration/livekit-server.test.yaml` sets `false`; check A4 | Deployment checklist (C1); a startup self-check against the server (G5, future) |
| **Owner's old publisher token** | With auto_create on, the owner's own old token could re-create a retired room. This is the user's own consent, not a confidentiality leak. | Flutter discards tokens (F15) | — |
| **Tombstone eviction** | After 10 000 closes, the oldest tombstones are evicted (counted in `dropped_retired`). | The route re-check and the monotonic generation remain the primary guards | Persist with sessions (PostgreSQL) |
| **Coarse withdrawal** | Withdrawing one media type disconnects everyone (G7). | — | Optional later: `mute_published_track` |
| **Restart** | Generation and sessions are in memory. After a restart, every session gives 401, and pending closes are lost (G4). | `empty_timeout = 300` s on rooms | PostgreSQL persistence (**NOT VERIFIED**; migration `0003` prepared, not executed) |

## 6. Rollback

If D21 is rejected, return `derive_room_name(session_id, 0)` everywhere (one line). Keep the tombstones and the atomic snapshot: they are independent fixes. The regression suites show what would reopen.
