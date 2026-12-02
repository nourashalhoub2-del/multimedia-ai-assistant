# Proposal: dashboard pairing code

| Field | Value |
|-------|-------|
| Status | **PROPOSAL — not approved, not implemented** |
| Date | 2026-11-18 |
| Affects | Backend (sessions API), Flutter app, dashboard Session Viewer |
| Contract impact | Additive: two new endpoints, no change to existing ones |

## 1. Problem

To watch a session, the helper must type two values into the dashboard: the Session ID (a 36-character UUID) and a viewer credential (`vs_` plus about 43 random characters).

In the 2026-11-18 B3 test, this was the slowest step:

- The values can't be dictated or typed reliably.
- The user is blind or has low vision and can't easily read them out.
- Leaving the app to copy them into a messaging app ends a streaming session.
- The tester ended up reading them from the phone with `adb shell uiautomator dump`. That only works with a USB cable and a developer setup.

## 2. Proposal

The phone shows (and can speak) a **short, single-use pairing code**. The helper types the code into the dashboard, and the backend exchanges it for a normal viewer credential.

```
Phone (owner)                          Backend                         Dashboard (helper)
  "Share with dashboard"  ──POST /sessions/{id}/pairing-codes──►
                          ◄── { code: "K7QM-4XRT", expires_at } ──
  shows + speaks code
                                                     ◄── POST /pairing-codes/redeem { code } ──
                                       checks code, issues viewer grant
                                                     ── { session_id, credential } ──►
  "Dashboard connected"  ◄── (status poll / data event)
```

The viewer credential the dashboard receives is the same one `POST /sessions/{id}/viewer-grants` issues today. Everything after pairing stays as it is: LiveKit viewer token, history, operator messages.

## 3. API sketch

### 3.1 `POST /sessions/{session_id}/pairing-codes` (owner only)

Response `201`:

```json
{ "code": "K7QM-4XRT", "expires_at": "2026-11-18T23:12:30Z" }
```

- **Code format:** 8 characters from the Crockford base32 alphabet (no `I L O U`), shown as `XXXX-XXXX`. That gives about 40 bits of entropy.
- **TTL:** 120 seconds.
- **One live code per session:** creating a new one revokes the previous one.
- **Errors:** `401`/`403` as other owner routes; `409 viewer_grant_limit` if no grants are left; `429`.

### 3.2 `POST /pairing-codes/redeem` (no bearer)

Request: `{ "code": "k7qm4xrt" }`. Case and the dash are ignored.

Response `201`: the same body as `POST /viewer-grants`, `{ "session_id": "…", "credential": { …role: "viewer"… } }`.

Errors:

- `404 pairing_code_invalid` for unknown, expired or already-used codes. All three return the same error so the response gives an attacker no signal.
- `409 viewer_grant_limit`.
- `429` (rate limited).

## 4. Security

| Risk | Mitigation |
|------|------------|
| Guessing codes | Codes are single-use and expire after 2 minutes. Redeem is rate-limited per client IP (e.g. 10/min) and globally. After 5 failed redeems, all of that session's codes are revoked. |
| Code leak (shoulder-surfing, screen share) | Short TTL; the phone shows "Dashboard connected" and can revoke the grant. Optional: the owner confirms each new viewer on the phone (open question 1). |
| Code reuse after the session | Codes are deleted on session end, consent withdrawal and purge. A redeemed code can never be used again. |
| Logs | Codes are stored hashed (like credentials). Log redaction covers the code pattern; codes are never logged on either client. |
| Exceeding the viewer limit | Redeem consumes a viewer grant and is subject to `MAX_VIEWER_GRANTS_PER_SESSION`. |

A pairing code only grants the **viewer** role. Owner rights never leave the phone.

## 5. Accessibility (phone)

- The code is spoken with TTS in groups ("K, 7, Q, M — 4, X, R, T") and can be repeated.
- Large text, high contrast, no ambiguous characters (`0/O`, `1/I/L` are excluded by the alphabet).
- The remaining validity is announced only near expiry, not every second. "New code" is one large button.
- The result ("Dashboard connected" or "Code expired") is announced through a live region.

## 6. Alternatives considered

| Option | Why not (for now) |
|--------|-------------------|
| Keep typing the Session ID and credential | Works, but this is the B3 pain point. Keep it as a fallback for testers. |
| QR code shown on the dashboard, scanned by the phone | Asks a blind user to aim the camera at a screen, and the camera is already in use for the session. |
| QR code shown on the phone, scanned by the dashboard | Needs a webcam on the helper's side, plus a camera permission flow in the dashboard. |
| Share sheet / messaging app | Leaving the app ends the streaming session; sends a long-lived secret through a third-party app. |
| Account-based pairing (helper logs in, owner picks a contact) | Needs user accounts, which are out of scope for the MVP. |

## 7. Implementation outline (if approved)

1. **Backend:**
   - Storage: an in-memory registry, plus a PostgreSQL table `session_pairing_codes` (hashed code, session, expiry, attempts, used_at).
   - The two routes, rate limiting and log redaction.
   - Tests: expiry, single use, brute-force lockout, grant limit, session isolation, purge on end.
2. **Flutter:**
   - The Share dialog shows the code (big) and keeps "Show full credential" as an advanced option.
   - TTS readout; tests with a fake transport.
3. **Dashboard:** a "Pairing code" field in Session Viewer that calls redeem and then follows the existing connect flow. The manual Session ID + credential form stays.
4. **Docs:** add §3.x to `docs/session-auth-contract.md` and update the B3 quick start.

The estimated size is small to medium. There's no new dependency on any side.

## 8. Open questions

1. Should the owner approve each redeemed code on the phone, or is the short TTL enough?
2. Should a code be shown only while streaming, or also for local-only sessions (history/answers only)?
3. Is a 120-second TTL right for helpers who are being talked through it on the phone?
4. Arabic TTS readout of Latin letters and digits needs native-speaker review.
