# LiveKit self-hosted server — LAN deployment and troubleshooting (Task 14)

| Field | Value |
|-------|--------|
| **Scope** | ViewSense MVP — phone **publisher**, dashboard **viewer**, optional **operator** |
| **Stack** | `livekit/livekit-server` via `livekit/docker-compose.example.yml` |
| **Secrets** | `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` in untracked `.env` only |

---

## 1. What the codebase already does

| Piece | Location | Behaviour |
|-------|----------|-----------|
| Token API | `POST /api/v1/livekit/token` | Session bearer; roles `publisher` / `viewer` / `operator` |
| URL handed to clients | `LiveKitTokenResponse.livekit_url` | **`settings.LIVEKIT_URL` verbatim** — must be reachable from phone and laptop |
| Flutter | `livekit_publisher.dart` | `Room.connect(token.livekitUrl, jwt)` |
| Dashboard | `LiveStreamPanel.tsx` | Same URL from token API |
| Grants | `token.py` | Publisher: publish A/V per consent; viewer: subscribe only; operator: data only |
| Integration tests | `tests/integration/test_livekit_real_server.py` | Opt-in `LIVEKIT_INTEGRATION=1`; loopback/LAN URLs only |

**Common misconfiguration:** backend on `0.0.0.0:8000` but `LIVEKIT_URL=ws://127.0.0.1:7880`. The phone uses the API-returned URL and **cannot** reach loopback on the laptop.

---

## Preflight CLI (no Docker pull)

From repo root:

```powershell
python scripts/livekit_preflight.py ws://127.0.0.1:7880
python scripts/livekit_preflight.py ws://192.168.x.x:7880 --phone-test
```

Exit **0** when TCP succeeds and the `/rtc` signalling endpoint responds. On LiveKit **1.8.x**, an unauthenticated probe receives **HTTP 401** on `/rtc` (reported as `signaling_auth_required`) — that still proves signalling is up; a full **101** upgrade requires a valid JWT. Use `--phone-test` to reject loopback URLs for mobile publishers.

**Wave 8 audit:** `ws://127.0.0.1:7880` → `tcp_connect_failed:ConnectionRefusedError` (no server). Task **14** remains **BLOCKED** / **NOT VERIFIED**.

---

## 2. LAN IP discovery (this machine example)

Run on the LiveKit host:

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' } | Format-Table IPAddress, InterfaceAlias
```

Example from audit session: **`192.168.1.119` (Wi‑Fi)**. Use the interface that shares the subnet with the phone.

---

## 3. Required environment

### Backend `.env`

```env
MEDIA_STREAMING_ENABLED=true
SESSION_AUTH_MODE=enforced
APP_ENV=development

LIVEKIT_API_KEY=devkey
LIVEKIT_API_SECRET=<至少 32 字符 random; never commit>
LIVEKIT_URL=ws://192.168.1.119:7880

# Optional: close rooms via API when session ends (dev/test only)
LIVEKIT_ROOM_CONTROL=livekit
```

### Flutter (phone → **backend** HTTP, not LiveKit URL directly)

```bash
flutter run --dart-define=VIEWSENSE_API_BASE_URL=http://192.168.1.119:8000/api/v1/
```

LiveKit URL comes from token response — set `LIVEKIT_URL` on the server as above.

### Dashboard

```env
VITE_API_BASE_URL=http://192.168.1.119:8000/api/v1/
```

CORS: ensure `CORS_ORIGINS` includes dashboard origin (e.g. `http://localhost:5173`).

---

## 4. Docker Compose steps (after approval)

> **Shortcut (2026-11-18):** `python scripts/livekit_lan_setup.py` does steps 2–4 (auto-detects the Wi-Fi IPv4, `--lan-ip` to override, random secret; never overwrites existing files without `--force`). Then `python scripts/sync_backend_livekit_env.py` aligns the backend `.env`.

1. Start **Docker Desktop** (engine running — required). It does not always start with Windows: check it again **after every reboot**.
2. Copy templates:

   ```powershell
   cd livekit
   copy docker-compose.example.yml docker-compose.yml
   copy config\livekit.lan.example.yaml config\livekit.lan.yaml
   ```

3. Edit `config/livekit.lan.yaml`: set `rtc.node_ip` to **`192.168.1.119`** (your LAN IP).
4. Create `livekit/.env` (gitignored):

   ```env
   LIVEKIT_API_KEY=devkey
   LIVEKIT_API_SECRET=<same as backend>
   ```

5. **After image pull approval:** `docker compose pull` then `docker compose up -d`.
6. Preflight:

   ```powershell
   python scripts/livekit_preflight.py ws://192.168.1.119:7880
   python scripts/livekit_preflight.py ws://192.168.1.119:7880 --phone-test
   ```

---

## 5. Ports and firewall (Windows host)

| Port | Protocol | Purpose |
|------|----------|---------|
| **7880** | TCP | WebSocket signalling (`ws://`) |
| **7881** | TCP + UDP | RTC over TCP (fallback) / UDP |
| **7882** | UDP | WebRTC media — single-port UDP mux (`rtc.udp_port: 7882`) |

Inbound rules needed: **TCP 7880, 7881; UDP 7881, 7882**, plus **TCP 8000** for the backend API.

Equivalent to the rules opened for the 2026-11-18 phone test (Private profile only; rule names are suggestions):

```powershell
# Elevated PowerShell, team approval required. Private profile only (home/lab Wi-Fi).
New-NetFirewallRule -DisplayName "ViewSense LiveKit TCP" -Direction Inbound -Action Allow `
  -Protocol TCP -LocalPort 7880,7881 -Profile Private
New-NetFirewallRule -DisplayName "ViewSense LiveKit UDP" -Direction Inbound -Action Allow `
  -Protocol UDP -LocalPort 7881,7882 -Profile Private
New-NetFirewallRule -DisplayName "ViewSense backend" -Direction Inbound -Action Allow `
  -Protocol TCP -LocalPort 8000 -Profile Private

# The Wi-Fi network itself must be "Private", or the rules do not apply:
Get-NetConnectionProfile          # NetworkCategory : Private
# Remove the rules after testing:
Remove-NetFirewallRule -DisplayName "ViewSense LiveKit TCP","ViewSense LiveKit UDP","ViewSense backend"
```

*Updated 2026-11-18:* the example config no longer uses a UDP port range (`rtc.port_range_start/end`,
compose `50000-50100:50000-50100/udp`). Windows reserves dynamic UDP ranges in that area
(Hyper-V/WinNAT; check with `netsh int ipv4 show excludedportrange protocol=udp`), and
`docker compose up` failed with `ports are not available: ... 50083`. All media now goes through UDP 7882.

Firewall changes need **explicit team approval**. Without rules, LAN clients may connect signalling but fail ICE (no video).

**Do not** claim video works until a real publisher track is visible on the dashboard.

---

## 6. Verification ladder (evidence, not mocks)

### Tier A — No media (approved in CI)

```powershell
cd backend
$env:LIVEKIT_INTEGRATION="1"
$env:LIVEKIT_URL="ws://127.0.0.1:7880"   # or LAN IP when testing from another device
$env:LIVEKIT_API_KEY="devkey"
$env:LIVEKIT_API_SECRET="<secret>"
python -m pytest tests/integration/test_livekit_real_server.py -q -rs
```

Covers: room service, token validate, backend token route wired to real server.

### Tier B — Publisher → viewer (manual MVP)

**Step-by-step:** [`docs/b3-first-real-video-test.md`](b3-first-real-video-test.md) (section F also shows how to read the Session ID and viewer credential from the phone with `adb shell uiautomator dump`).

1. Backend + LiveKit up; session with `camera` + `live_stream` consent.
2. Phone: publish via Flutter LiveKit publisher.
3. Dashboard: viewer grant → Live stream panel → see remote video track.
4. Capture: dashboard phase `connected`, participant identity `mobile-{session_id}`.

### Tier C — Frame sampler (Task 27)

Requires approved `livekit` Python RTC package and `LIVEKIT_FRAME_SAMPLER_ENABLED=true` — separate from Task 14 video path.

---

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Token 503 `streaming_disabled` | `MEDIA_STREAMING_ENABLED=false` | Set true (dev/test) |
| Token 503 LiveKit not configured | Missing `LIVEKIT_*` | Fill `.env`, restart API |
| Phone WS timeout | `LIVEKIT_URL` is loopback | Use LAN IP in backend |
| Signalling OK, black video | `node_ip` wrong / UDP blocked | Re-run `scripts/livekit_lan_setup.py --force` on a new network; allow UDP 7881, 7882 |
| `docker compose up`: `ports are not available ... 500xx/udp` | Old compose maps the reserved UDP range `50000-50100` | Use the current example (UDP 7882 only); regenerate with `scripts/livekit_lan_setup.py --force` |
| Dashboard 403 on token | Viewer used `publisher` role | Use `viewer` only (`viewerToken.ts` enforces) |
| Room not found / `requested room does not exist` | `auto_create: false` and `LIVEKIT_ROOM_CONTROL=none` | Set `LIVEKIT_ROOM_CONTROL=livekit` (`scripts/sync_backend_livekit_env.py --streaming on` does this), restart uvicorn, start a new session |
| Docker pipe error | Docker Desktop stopped (e.g. after a reboot) | Start Docker Desktop, wait for *Engine running*, retry compose |

---

## 8. Audit session evidence (2026-11-13)

| Check | Result |
|-------|--------|
| Docker Desktop engine | **FAILED** — `dockerDesktopLinuxEngine` pipe missing |
| `docker images livekit/livekit-server` | **Not queried** (engine down) |
| TCP 7880 on `127.0.0.1` / LAN IP | **No listener** (preflight expected fail until compose up) |
| JWT grant unit tests | **PASS** (pytest, no real server) |
| LAN publisher→viewer video | **NOT VERIFIED** — server not started |

**Task 14 status:** **BLOCKED** on Docker engine + approved image pull; deployment artifacts and preflight **added/updated** this session.

---

## 9. Related docs

- **`docs/architecture/connectivity-lan-and-remote.md`** — Task **53** LAN vs remote scenarios, CORS, T17 reconnect procedure
- `docs/livekit-real-server-test-plan.md`
- `livekit/README.md`
- `backend/tests/integration/livekit-server.test.yaml`
