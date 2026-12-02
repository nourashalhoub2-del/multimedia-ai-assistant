# Device ↔ backend ↔ dashboard integration procedure (Wave 10)

**Evidence types:** CONFIG = documented/env; LOCAL = unit/mock on dev machine; **LAN** = phone + laptop subnet; **VERIFIED** = recorded acceptance.

## Prerequisites checklist

| Step | Owner | Evidence |
|------|-------|----------|
| Flutter SDK 3.24.x on build machine | Dev | `flutter --version` |
| ViewSense FastAPI on LAN IP (not another app on :8000) | Dev | `GET /api/v1/capabilities` shows ViewSense fields |
| `LIVEKIT_URL=ws://<LAN-IP>:7880` | Dev | `python scripts/livekit_preflight.py … --phone-test` exit **0** (`signaling_auth_required` on LiveKit 1.8+ is OK) |
| UDP media ports match `livekit.lan.yaml` | Dev | Example deploy may use **50200–50300** if **50000–50100** is occupied on the host |
| Docker engine running (after approval to pull LiveKit image) | Dev | `docker ps` — **do not** use unrelated stacks on same ports |
| Phone `--dart-define=VIEWSENSE_API_BASE_URL=http://<LAN-IP>:<PORT>/api/v1/` | Dev | Settings/capabilities check in app |

**Audit machine (2026-11-14):** Flutter **absent**; Docker **running** (other containers on **8000**); LiveKit **7880 refused**; probe script available.

## Automated probe (safe)

```powershell
cd multimedia-ai-assistant
python scripts/integration_readiness_probe.py
python scripts/integration_readiness_probe.py --api-base http://192.168.x.x:8000/api/v1/ --livekit-url ws://192.168.x.x:7880
```

## Sequence A — HTTP Q&A without LiveKit (Tasks 31–32)

1. Backend: `SESSION_AUTH_MODE=enforced`, `VLM_PROVIDER=mock`.
2. Phone: start Camera session (camera consent only, no live stream).
3. History: **Refresh** → frames/history; ask English question.
4. Dashboard: open same `session_id` as viewer (viewer token + `SessionViewer`).
5. Confirm `GET /history` and `GET /frames` match mobile (HTTP authority).

**Mock vs real:** Mock VLM answers; not vision model inference.

## Sequence B — LiveKit publisher + dashboard viewer (Tasks 29–30, 14)

1. Start LiveKit server on LAN (Task **14** — `docker compose up` in `livekit/`; preflight exit **0**).
2. Copy `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` from `livekit/.env` into backend untracked `.env`; set `LIVEKIT_URL=ws://<LAN-IP>:7880` (**requires approval**).
3. Backend `MEDIA_STREAMING_ENABLED=true` (**requires explicit approval**).
4. Rebuild/install Flutter APK with same `VIEWSENSE_API_BASE_URL`; capabilities must show `media_streaming_enabled: true`.
5. Phone: camera + **live stream** consent → **Live** only when publisher phase `connected`.
6. Dashboard: viewer token → `LiveStreamPanel` phase `connected` + video element.
7. Optional: mobile `publishSessionEvent` after question → dashboard soft-refresh.

**NOT VERIFIED** until both clients show `connected` on a real room.

## Sequence C — Operator message (Tasks 51–52)

1. Dashboard: operator grant → `OperatorMessagingPanel` → send message (`message_id` in payload).
2. Phone: History shows operator card (inbox, **not** delivery ack to operator).
3. Cross-session: wrong `session_id` → rejected on mobile parse.

## Sequence D — Network interruption (Task 62, T17)

1. With active stream, disable Wi‑Fi 5s on phone (same subnet).
2. Expect: app stops preview/stream on pause; user must restart camera or use reconnect helper.
3. Queue: ask question while API down → “not delivered yet”; **Refresh** after recovery.

## Task 39 Week 2 gate

Update `viewsense-week2-gate-report.md` **only** when **Sequence B** steps 3–4 are **LAN VERIFIED** with real video. Mock tests alone **do not** pass the gate.

## APK install

See `remote-android-device-readiness.md`.