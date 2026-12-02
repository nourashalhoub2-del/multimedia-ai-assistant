# LiveKit remote / LAN integration checklist (Wave 9)

Tasks: **14, 27, 29, 30, 37, 39, 51, 52**

## Configuration verification (no server required)

- [ ] Backend `LIVEKIT_URL` reachable from **phone** subnet (preflight `--phone-test`).
- [ ] Flutter `VIEWSENSE_API_BASE_URL` points at laptop **LAN HTTP**, not localhost.
- [ ] Dashboard `VITE_API_BASE_URL` aligned; CORS includes dashboard origin.
- [ ] `SESSION_AUTH_MODE=enforced`; tokens scoped to `session_id`.
- [ ] Operator grants: dashboard `operator` role; mobile `publisher` receives `operator_message`.
- [ ] Payload: `message_id` on publish; mobile accepts legacy `ts` dedupe.

## Runtime verification (**NOT RUN** on audit machine)

- [ ] LiveKit server process listening (`scripts/livekit_preflight.py` exit **0**).
- [ ] Phone joins room; dashboard viewer sees video.
- [ ] Brief Wi‑Fi drop (**T17**) — document observed behavior; use Task 62 UI states.
- [ ] Operator message appears on mobile history card (not an ack).

## Security

- No JWT or API secrets in `publishData` JSON (contract tests).
- WSS recommended for non-LAN; LAN MVP may use `ws://` per team policy only.

## Diagnostics

```powershell
python scripts/livekit_preflight.py ws://<host>:7880
python scripts/livekit_preflight.py ws://<host>:7880 --phone-test
```

Exit **1** + `ConnectionRefused` = server **BLOCKED** (current audit state).