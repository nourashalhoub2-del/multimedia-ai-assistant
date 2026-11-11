# Self-hosted LiveKit (LAN) — scaffold only

**Status:** Documentation and compose template only. **No images are pulled** by this step.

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

Edit `livekit/docker-compose.example.yml` with your LAN IP and secrets, then:

```powershell
cd livekit
copy docker-compose.example.yml docker-compose.yml
# After approval:
# docker compose up -d
```

See also: `docs/livekit-real-server-test-plan.md`, `backend/tests/integration/livekit-server.test.yaml`.
