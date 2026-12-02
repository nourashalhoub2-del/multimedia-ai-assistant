# Task 62 — Network interruption and reconnection (T17)

| Field | Value |
|-------|--------|
| **Official task** | 62 — Network interruption and reconnection tests |
| **Related** | T17 (`testing-and-demo-plan.md`), Tasks **29/31/51** mobile paths |
| **Evidence on audit machine** | Offline/unit tests only — **no** Wi‑Fi kill test, **no** LiveKit server |

## Documented behavior (implementation)

### HTTP API (Task 31)

| Event | Behavior |
|-------|----------|
| Transient 5xx / transport error | `RetryingJsonHttpTransport` — **≤3** attempts, exponential backoff capped at **8s** |
| **401 / 403** | **No** retry; pending question queue **cleared**; UI shows session ended / unauthorized |
| **429** | Retry with backoff; may queue question if still failing |
| Pending questions | `PendingQuestionQueue` max **8**; flush on **Refresh**; `client_request_id` for idempotency hint |
| UI | **“Question saved… (not delivered yet)”** — never implies answer delivery |

### LiveKit publisher (Task 29)

| Event | Behavior |
|-------|----------|
| App pause / tab hidden | Publishing tracks stop while the owner session is retained; resume automatically reconnects with a new publisher token |
| Network disconnect | UI shows **“Reconnecting live stream…”** and automatically makes at most 3 attempts with bounded backoff |
| Token **401/403** or exhausted reconnect | Retry stops; UI shows one **“Start again”** recovery action |
| Operator messages | `OperatorMessageReceiver` dedupe; inbox cleared on disconnect; **no** delivery ack |
| `message_id` | Preferred dedupe key; legacy `ts`-only payloads still accepted |

### Dashboard / contract

- Operator `message_id` + stale rejection unchanged (Wave 8).
- Session events dedupe resets on reconnect (`SessionEventDedupe.reset`).

## Manual T17 (requires Task 14 + physical phone)

1. Phone + laptop on same LAN; `LIVEKIT_URL` uses LAN IP (`--phone-test` preflight).
2. Start camera session with live-stream consent; confirm **Live** only when `connected`.
3. Disable Wi‑Fi **5 seconds**; re-enable.
4. Expected (when server returns): the app shows the reconnecting state and restores the stream automatically. If bounded reconnect fails, it shows one **Start again** action.

**NOT VERIFIED** on audit laptop (no LiveKit server, no device run).

## Tests (offline)

| Location | Kind |
|----------|------|
| `frontend/mobile_flutter/test/network_retry_policy_test.dart` | Policy |
| `frontend/mobile_flutter/test/pending_question_queue_test.dart` | Queue bounds |
| `frontend/mobile_flutter/test/resilient_session_data_client_test.dart` | Queue + flush |
| `frontend/mobile_flutter/test/livekit_reconnect_task62_test.dart` | Fake transport reconnect |
| `frontend/mobile_flutter/test/camera_screen_test.dart` | Disconnect and app-pause reconnect UI |
| `backend/tests/test_livekit_dead_room_retry.py` | Ended session and bounded missing-room retries |
| `backend/tests/test_network_interruption_offline.py` | Doc + contract guards |
