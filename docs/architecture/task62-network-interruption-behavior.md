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
| App pause / tab hidden | Camera screen **stops** preview and LiveKit (`didChangeAppLifecycleState`) — **not** “still live” |
| Manual reconnect | `LiveKitPublisherController.attemptReconnect(maxAttempts: 3)` — bounded backoff |
| Token **401/403** on reconnect | **Stop** retrying; `error` phase; user must start a new session |
| Operator messages | `OperatorMessageReceiver` dedupe; inbox cleared on disconnect; **no** delivery ack |
| `message_id` | Preferred dedupe key; legacy `ts`-only payloads still accepted |

### Dashboard / contract

- Operator `message_id` + stale rejection unchanged (Wave 8).
- Session events dedupe resets on reconnect (`SessionEventDedupe.reset`).

## Manual T17 (requires Task 14 + physical phone)

1. Phone + laptop on same LAN; `LIVEKIT_URL` uses LAN IP (`--phone-test` preflight).
2. Start camera session with live-stream consent; confirm **Live** only when `connected`.
3. Disable Wi‑Fi **5 seconds**; re-enable.
4. Expected (when server returns): user may tap **Refresh** / restart camera to reconnect; app must **not** show “delivered” for unsent questions.

**NOT VERIFIED** on audit laptop (no LiveKit server, no device run).

## Tests (offline)

| Location | Kind |
|----------|------|
| `frontend/mobile_flutter/test/network_retry_policy_test.dart` | Policy |
| `frontend/mobile_flutter/test/pending_question_queue_test.dart` | Queue bounds |
| `frontend/mobile_flutter/test/resilient_session_data_client_test.dart` | Queue + flush |
| `frontend/mobile_flutter/test/livekit_reconnect_task62_test.dart` | Fake transport reconnect |
| `backend/tests/test_network_interruption_offline.py` | Doc + contract guards |