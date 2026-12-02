# Self-hosted LiveKit (LAN) — Task 14

**Status (2026-11-13):** Deployment guide + compose + LAN RTC config added. **Server not verified** on audit laptop (Docker Desktop engine was stopped; no listener on :7880).

**Authoritative runbooks:** `docs/livekit-lan-deployment.md` (Task **14**), `docs/architecture/connectivity-lan-and-remote.md` (Task **53**)

Use this when the team approves running LiveKit OSS on the same LAN as the Flutter phone and React dashboard.

## Prerequisites

- Docker Desktop (team approval required before `docker compose pull`).
- Ports open on the LAN host (team approval): **TCP 7880, 7881; UDP 7881, 7882**.
  Media uses the single-port UDP mux `rtc.udp_port: 7882` — no UDP port range (Windows reserves
  ports around 50000–50100 and `docker compose up` fails with "ports are not available").
- API key/secret in `.env` (never commit).

## Environment (backend + clients)

```env
LIVEKIT_URL=ws://<LAN_IP>:7880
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
# From the repo root. Creates docker-compose.yml, config\livekit.lan.yaml (node_ip = detected
# Wi-Fi IPv4) and livekit\.env (key devkey, random secret). Never overwrites without --force.
python scripts\livekit_lan_setup.py            # or: --lan-ip <LAN_IP>
cd livekit
# After Docker Desktop is running and image pull is approved:
docker compose up -d
cd ..
python scripts\livekit_preflight.py ws://<LAN_IP>:7880 --phone-test
python scripts\sync_backend_livekit_env.py      # backend .env + dashboard .env.local (streaming off)
```

On a new Wi-Fi network: `python scripts\livekit_lan_setup.py --force` (new secret too), restart
LiveKit, then re-run `sync_backend_livekit_env.py`.

See also: `docs/livekit-real-server-test-plan.md`, `backend/tests/integration/livekit-server.test.yaml`.
