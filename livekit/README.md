# Self-hosted LiveKit (LAN) — Task 14

**Status (2026-11-13):** Deployment guide + compose + LAN RTC config added. **Server not verified** on audit laptop (Docker Desktop engine was stopped; no listener on :7880).

**Authoritative runbooks:** `docs/livekit-lan-deployment.md` (Task **14**), `docs/architecture/connectivity-lan-and-remote.md` (Task **53**)

Use this when the team approves running LiveKit OSS on the same LAN as the Flutter phone and React dashboard.

## Prerequisites

- Docker Desktop (team approval required before `docker compose pull`).
- Ports open on the LAN host (default **7880** TCP/UDP per LiveKit docs).
- API key/secret in `.env` (never commit).

## Environment (backend + clients)

```env
LIVEKIT_URL=ws://192.168.1.50:7880
LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=<generate-long-secret>
MEDIA_STREAMING_ENABLED=true
```

Backend issues tokens via `POST /api/v1/livekit/token` (session-bound). Roles:

- **publisher** — phone (owner credential).
- **viewer** — dashboard read-only.
- **operator** — dashboard data/RPC only (no A/V publish).

## Compose template

```powershell
cd livekit
copy docker-compose.example.yml docker-compose.yml
copy config\livekit.lan.example.yaml config\livekit.lan.yaml
# Edit config\livekit.lan.yaml → rtc.node_ip = your Wi‑Fi IPv4
# After Docker Desktop is running and image pull is approved:
# docker compose up -d
python ..\scripts\livekit_preflight.py ws://<your-lan-ip>:7880 --phone-test
```

See also: `docs/livekit-real-server-test-plan.md`, `backend/tests/integration/livekit-server.test.yaml`.
