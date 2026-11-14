# LiveKit session data events (Task 37)

Versioned JSON payloads sent with LiveKit `publishData` from the **mobile publisher** to **dashboard viewers**. These are **notifications only** — not authoritative Q&A. Dashboards must refresh via authenticated HTTP (`GET /history`, `GET /frames`).

## Schema version **1**

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `schema_version` | `number` | yes | Must be `1` |
| `event` | `string` | yes | See events below |
| `session_id` | `string` (UUID) | yes | Must match the viewer's connected session |
| `language` | `en` \| `ar` | yes | Question language hint |
| `voice` | `boolean` | yes | `true` if submitted via voice route |
| `ts` | ISO-8601 UTC string | yes | Publisher clock; used for deduplication |

### Events

| `event` | Emitter | Dashboard action |
|---------|---------|------------------|
| `question_submitted` | Mobile (History / voice flow) | Soft-refresh history + frames from API |

## Security

- Dashboard uses **viewer** tokens (subscribe-only, no `publishData`).
- Reject payloads whose `session_id` does not match the viewer session.
- Never render `event` payload text as an answer without API verification.

## Schema version **1** — `operator_message` (Task 51)

Dashboard **operator** grant → mobile **publisher** participant (data only).

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `schema_version` | `number` | yes | Must be `1` |
| `event` | `string` | yes | `operator_message` |
| `session_id` | UUID string | yes | Must match publisher session |
| `text` | `string` | yes | 1–500 chars; **not** Q&A authority |
| `ts` | ISO-8601 UTC | yes | Reject stale (>10 min default) |
| `message_id` | UUID string | optional | **Recommended** on publish; stable dedupe when LiveKit replays or `ts` collides |

**Dedupe key (mobile):** `{session_id}|operator_message|{message_id}` when `message_id` is set; otherwise `{session_id}|operator_message|{ts}`.

**Security:** Never include JWTs, refresh tokens, or API keys in operator payloads.

Mobile validates session binding, size, schema, dedupe. Receipt is **not** delivery ack to operator (Task 52).

Shared fixtures: `tests/fixtures/livekit_data_contract.json`.

## Implementations

| Client | Module |
|--------|--------|
| Flutter mobile | `lib/livekit/session_events.dart`, `operator_messages.dart` |
| React dashboard | `src/livekit/sessionEvents.ts`, `operatorMessages.ts` |
