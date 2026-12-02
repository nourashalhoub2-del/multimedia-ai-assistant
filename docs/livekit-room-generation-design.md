# LiveKit Old-Token Rejoin: Per-Consent-Generation Rooms (D20/D21)

| Field | Value |
|-------|-------|
| **Status** | **Backend implemented and model-tested; NOT verified against a real LiveKit server.** Streaming stays disabled (`MEDIA_STREAMING_ENABLED=false`). |
| **Date** | 2026-11-09 |
| **Owner** | Member 3 (backend) |
| **Coordination** | Contract change **proposed** for Codex/team approval (§4). The shared `docs/session-auth-contract.md` was **not edited**. |
| **Related** | `docs/livekit-room-control-design.md` (room close/create), contract D6, D17, D20, D21 |

## 1. The gap

LiveKit access tokens are JWTs; they cannot be revoked and stay valid until `exp`. Before this change, a session used a single room, `assist-{session_id}`, for its whole life. After a consent withdrawal the backend deleted that room. But once the owner re-granted consent and the room was re-created, **any token issued before the withdrawal** could join again with its old grants. In particular, a dashboard viewer token could receive the owner's new stream, or a publisher token could still carry the microphone source.

## 2. Options compared

| Option | How it closes the gap | Residual risk | Needs real server to work? | Client impact |
|---|---|---|---|---|
| **A. Short-lived tokens** (e.g. TTL 60–300 s) | Shrinks the window in which an old token is valid | The gap remains within the TTL. The verifier clock-skew leeway extends it (livekit-api `TokenVerifier` default is 60 s, test-documented; the server's value is unverified). Connected clients keep their connection regardless of TTL. | No | Clients must fetch tokens more often for reconnects |
| **B. Per-consent-generation rooms** | Every media-consent withdrawal moves the session to a new room name. An old token's **room grant** names the retired room, so it can never join the current room. | Relies on LiveKit enforcing the JWT room grant, which is core LiveKit behaviour but unverified here. A retired room can be re-created empty by an old token if `auto_create` is on, but the owner's current stream is not there. | No (enforced by the JWT grant) | Room name changes after a withdrawal; clients must use `room_name` from the token response |
| **C. Server-side restrictions**: `room.auto_create: false`, webhook-based participant checks/kicks, `RemoveParticipant`/`DeleteRoom` | Retired rooms cannot be rejoined at all; joins are audited | Needs configuration plus a reachable webhook endpoint; no native JWT revocation list in LiveKit | **Yes** | None |

## 3. Recommendation (local university prototype)

**B as the core fix, plus C1 (`auto_create: false`) and the existing room close as defense in depth. A remains optional (decision D20).**

B is the simplest design that does not depend on server-side state the backend cannot see. It is a pure function of (session, generation), enforced by the token signature. C2 (webhooks) is not needed for the prototype.

### Implemented (backend only)

| Rule | Where |
|---|---|
| Room name = `assist-{session_id}` for generation 0 (unchanged), `assist-{session_id}-g{n}` for n ≥ 1 | `registry.derive_room_name` |
| Any `camera`/`microphone`/`live_stream` change from true → false increments the generation. Re-granting, granting more, or changing `policy_version` does not. | `InMemorySessionRegistry.update_consent` |
| On increment, the **previous** room is closed (DeleteRoom); the new room is not created until a token is issued | `api/v1/sessions.py` |
| Token room grant, response `room_name`, and `ensure_room` all use the **current** generation; a requested `room_name` other than the current one → `403 room_not_permitted` | `api/v1/livekit.py`, `services/livekit/token.py` |
| Session end closes the **current** generation room | unchanged route, generation-aware name |
| The room controller accepts only `assist-<uuid4>` or `assist-<uuid4>-g<n>` (n without leading zero, ≤ 6 digits) | `room_control._ROOM_NAME` |
| A retired room is never re-created by the backend: tombstoned before the close call, whatever its outcome (rev 2026-11-10; previously only while a close was pending) | `LiveKitRoomController.ensure_room` |
| Consent and room are read atomically; after `ensure_room` the route re-checks, closes the room again and withholds the token if a withdrawal or end raced it | `registry.media_snapshot`, `api/v1/livekit.py` |
| Audit: `consent_updated` records `{"room_generation": n}` (a count) on increment | registry |
| Persistence prepared: `0003_session_room_generation.sql` (additive `room_generation integer NOT NULL DEFAULT 0 CHECK (>= 0)`) | dry-run verifier PASS; **not executed** |

## 4. API and client behaviour changes (PROPOSED for Codex/team approval)

**No request or response field was added, removed or retyped.** Only the *value* of existing `room_name` fields can differ, and only after the first withdrawal:

| # | Field / behaviour | Before | After | Current Flutter impact |
|---|---|---|---|---|
| F13 | `room_name` in `SessionResponse` (`POST /sessions`, `GET /sessions/{id}`, `PUT /consent`, `POST /end`) | Always `assist-{id}` | `assist-{id}` until the first media-consent withdrawal, then `assist-{id}-g{n}` | **None.** Flutter reads only `session.session_id`; it ignores the `PUT /consent` and `/end` bodies |
| F14 | `room_name` in `POST /livekit/token` response and the JWT room grant | Always `assist-{id}` | Current generation room | **None now** (Flutter makes no LiveKit calls). Future clients must join the `room_name` **from the token response**, never a cached or derived value |
| F15 | Client behaviour after a disconnect caused by withdrawal or end | — | Do **not** reconnect with the old token; request a new token (the room may have changed) | Future LiveKit client work |
| F16 | Requesting the old room name explicitly | 403 if ≠ `assist-{id}` | 403 if ≠ the current generation room | None |

The consolidated proposal with exact line-by-line corrections, F17 (race-time 503) and the risk register is `docs/livekit-contract-change-proposal.md`.

**Proposed contract text for §2.4** (to be applied with Codex's agreement, not unilaterally):

> Room: `assist-{session_id}` for consent generation 0, then `assist-{session_id}-g{n}` after the n-th media-consent withdrawal. Always derived by the server. Clients must join the `room_name` returned by `POST /livekit/token` and must request a new token after any disconnect.

**Rollback:** if the team rejects B, return `derive_room_name(session_id, 0)` everywhere. That is a one-line revert, and the regression tests in §5 show what would reopen.

## 5. Regression tests (backend only; model and fakes)

`backend/tests/test_livekit_room_generation.py` (24 tests) uses `LiveKitServerModel`. It is a **model** of LiveKit's documented join rules: it verifies JWTs with the real `livekit-api` `TokenVerifier`, enforces room grant equality, has an `auto_create` switch, and serves as the room controller's RoomService. It is **not** LiveKit.

| Area | Tests |
|---|---|
| Consent withdrawal | Withdrawal retires the room and disconnects participants; each of the 3 media fields starts a new generation; non-withdrawing changes and extra grants keep the room; repeated withdrawals close g0, g1, g2 in turn |
| Room recreation | Re-grant creates only the new generation room; a retired room with a failed close is never re-created (`test_livekit_room_control.py`) |
| Old-token rejection | Old viewer token → new room: `room_grant_mismatch`; old token → retired room with `auto_create` off: `room_not_found`; with `auto_create` on: it reaches only an empty retired room, and the owner's current stream is elsewhere; old room name requested back → 403 |
| Session isolation | Generations are per session; tokens never cross sessions (including after another session's withdrawal) |
| Expiry | Expired session → 401 and no room created; the LiveKit token expires with the session (0 s leeway); within a 60 s leeway an expired token is still accepted (documents the limit of option A) |
| End | Ending closes the current generation and the closed room stays closed |
| Compatibility | Generation-0 name is unchanged; the generation is audited as a count; the room controller regex accepts derived names and rejects malformed suffixes; streaming is still disabled by default |
| Registry contract | 3 backend-independent tests (postgres placeholders skipped) |

## 6. Limitations (honest status)

1. **Not verified on a real LiveKit server.** These must be checked on a self-hosted server before the fix can be called effective:
   - LiveKit rejects a join whose JWT room grant differs from the requested room;
   - DeleteRoom disconnects participants;
   - the actual JWT clock-skew leeway;
   - `room.auto_create: false` behaviour.
2. **The owner's own device** still holds its old publisher token; with `auto_create` on it could re-create the retired room. This is not a confidentiality risk to the user (it is the user's own consent), and Flutter discards the token.
3. **Viewers are re-admitted after re-grant** (D17 policy): a viewer with a valid *backend* viewer credential can obtain a new-generation token. Withdrawal blocks viewers only until consent is re-granted.
4. **A pending close of a retired room** (LiveKit unreachable) leaves its participants connected until the retry succeeds. Retries are in-memory and lost on restart.
5. **Generation is in-memory** until PostgreSQL persistence (0003) is implemented. After a restart all sessions are gone anyway (401).
6. Every withdrawal of even one media type forces all participants to reconnect (coarse but safe).

## 7. Real-server verification plan (blocked: needs approval to start Docker and pull a LiveKit image)

Add to `docs/livekit-room-control-design.md` §7:

8. Issue a viewer token at g0, withdraw, re-grant, publish at g1 → the g0 viewer token **cannot** join g1, and with `auto_create: false` cannot join g0.
9. Measure the server's accepted clock skew on an expired token. Use it to decide D20 (TTL value).
10. Confirm DeleteRoom of g0 does not affect g1, or another session's room.

## 8. Decisions requested

| ID | Decision | Recommendation |
|---|---|---|
| D21 | Adopt per-consent-generation rooms (F13–F16) | **Adopt** |
| D20 | LiveKit token TTL | Optional defense in depth: reduce `LIVEKIT_TOKEN_TTL_SECONDS` from 3600 to 300 once the client token-refresh flow exists. Unchanged now. |
| C1 | LiveKit server `room.auto_create: false` | **Require** in the deployment checklist |
| D17 | Should withdrawal revoke viewer credentials instead of blocking them until re-grant? | Team/privacy decision; unchanged |
