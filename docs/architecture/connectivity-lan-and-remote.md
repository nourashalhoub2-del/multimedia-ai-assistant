# ViewSense — LAN MVP and remote connectivity (Task 53)

| Field | Value |
|-------|--------|
| **Roadmap** | Task **53** — LAN and remote connectivity documentation |
| **Related tasks** | **14** (LiveKit LAN server), **23** cloud/local comms, **24** remote device connectivity, **62** T17 reconnect |
| **Evidence on audit machine (2026-11-13)** | Docker engine **down**; preflight TCP **refused**; **no** LAN or remote E2E verified |
| **Cost scope** | LAN MVP targets **$0** self-hosted software; remote paths note TURN/VPN **operational** cost only |

---

## 1. Official requirement (roadmap)

| Field | Text |
|-------|------|
| **Title** | LAN and remote connectivity documentation |
| **Description** | Document **LAN MVP**: same subnet, self-hosted LiveKit URL, firewall rules, free **$0** scope. Document **Remote Device Connectivity (24)** separately: NAT/cellular needs **self-hosted TURN** or **VPN** — limitations (latency, setup). |
| **Purpose** | Cloud and Local Server Communication (**23**) vs Remote Device Connectivity (**24**) |
| **Expected result** | Reconnect after brief LAN drop (**test T17**); remote path only if team approves infra |

**Acceptance evidence still open:** Task **14** BLOCKED (no running LiveKit); **T17** not executed on this machine.

---

## 2. Three deployment scenarios

### 2.1 Local development (single machine)

| Component | Address pattern | Notes |
|-----------|-----------------|-------|
| Backend HTTP | `http://127.0.0.1:8000` or `http://localhost:8000` | `uvicorn` bind `127.0.0.1` or `0.0.0.0` |
| Dashboard | `http://localhost:5173` | `VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1/` |
| Flutter emulator | `http://10.0.2.2:8000` (Android emulator → host) | Not the same as physical phone |
| LiveKit | `ws://127.0.0.1:7880` | OK for **dashboard + backend on same PC** only |
| Media UDP | Often works on loopback | **Do not** assume phone can use `127.0.0.1` |

**Auth:** `SESSION_AUTH_MODE=enforced`; session bearer on all owner/viewer routes. Legacy mode is development-only.

**CORS:** `CORS_ORIGINS` must list dashboard dev origins (`http://localhost:5173`). Wildcard `*` only when `APP_ENV` is development/test (`config.py`).

**Limitation:** HTTP API working on loopback does **not** prove WebRTC/media on a physical phone.

---

### 2.2 LAN MVP (same Wi‑Fi / subnet) — primary sprint target

All devices use **RFC1918 private IPs** on the **same L2/L3 subnet** (e.g. `192.168.1.x`).

| Component | Who connects | Must use | Why not `127.0.0.1` |
|-----------|--------------|----------|---------------------|
| Backend REST | Phone, dashboard | `http://<host-lan-ip>:8000/api/v1/` | Loopback is the **phone’s** loopback, not the laptop |
| LiveKit signal | Phone, dashboard | `ws://<host-lan-ip>:7880` via token API | `LIVEKIT_URL` in backend `.env`; returned in `POST /livekit/token` |
| WebRTC media | Phone ↔ LiveKit | UDP **50000–50100** (+ TCP 7881) | ICE needs **advertised** `rtc.node_ip` = LAN IP (`livekit/config/livekit.lan.example.yaml`) |
| PostgreSQL | Backend only | `localhost` or docker network | Clients never connect directly |

#### Environment variables (no secrets in git)

| Variable | Role |
|----------|------|
| `MEDIA_STREAMING_ENABLED=true` | Unlocks LiveKit token route |
| `LIVEKIT_URL=ws://<LAN-IP>:7880` | Client-facing WebSocket |
| `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` | JWT signing (match LiveKit server keys) |
| `CORS_ORIGINS` | Include dashboard LAN URL if not using localhost |
| Flutter | `VIEWSENSE_API_BASE_URL=http://<LAN-IP>:8000/api/v1/` (`frontend/mobile_flutter/README.md`) |
| Dashboard | `VITE_API_BASE_URL=http://<LAN-IP>:8000/api/v1/` |

#### Connectivity layers (check separately)

| Layer | Probe | Pass means | Does **not** prove |
|-------|--------|------------|---------------------|
| HTTP API | `GET /api/v1/health` from phone browser or curl | Reachable FastAPI | LiveKit or media |
| LiveKit TCP | `python scripts/livekit_preflight.py ws://<LAN-IP>:7880` | Signalling port open | Video tracks |
| Phone-safe URL | `... --phone-test` | Not loopback | ICE / UDP |
| WebRTC / ICE | Manual: publish on phone, subscribe on dashboard | End-to-end media | Production scale |
| Frame ingest | `POST .../frames` with owner token | Vision pipeline | LiveKit sampler |

**Detailed LiveKit steps:** `docs/livekit-lan-deployment.md`, `livekit/README.md`.

---

### 2.3 Remote / cellular / different networks — separate from LAN MVP

Crossing **NAT**, **cellular**, or **internet** without same subnet requires extra infra. **Not** required for Week 2 gate unless team approves.

| Approach | Software cost | Operational notes |
|----------|---------------|-------------------|
| **VPN** (WireGuard, Tailscale, etc.) | $0 software | Phone joins LAN logically; then use **LAN MVP** addresses |
| **Self-hosted TURN** | $0 OSS (coturn, etc.) | CPU/bandwidth on host; config in LiveKit; latency ↑ |
| **Public LiveKit URL** | — | Needs TLS (`wss://`), hardened firewall, abuse review — **not** default MVP |

**Limitations to document for stakeholders:** setup time, jitter on cellular, battery, no guarantee of “safe navigation” features.

**Do not** expose backend or LiveKit to the public internet casually (see §4).

---

## 3. Client configuration reference

| Client | Config source | LiveKit URL |
|--------|---------------|-------------|
| Flutter mobile | `VIEWSENSE_API_BASE_URL` dart-define | From `POST /api/v1/livekit/token` → `livekit_url` (`livekit_publisher.dart`) |
| Dashboard | `VITE_API_BASE_URL` | Same token response (`viewerToken.ts`, `LiveStreamPanel.tsx`) |
| Backend | `LIVEKIT_URL` in `.env` | Issued verbatim to clients |

Session isolation: tokens are **session-bound**; `session_id` in body must match bearer credential (`authorize_session`).

---

## 4. Security and deployment boundaries

| Topic | Development / LAN MVP | Production (not verified in ViewSense audit) |
|-------|----------------------|-----------------------------------------------|
| `APP_ENV` | `development` allows some relaxed gates | `production` refuses frame ingestion without team approval |
| TLS | `ws://` + `http://` acceptable on trusted LAN | Prefer `wss://` + `https://` for any non-LAN |
| CORS | Explicit origin list; no credentials | Never `*` with credentials (`main.py`) |
| Secrets | `.env` gitignored only | Rotation policy; Task **67** token hardening |
| Firewall | Inbound TCP 8000, 7880; UDP 50000–50100 — **team approval** | Principle of least exposure |
| Public bind | `0.0.0.0` on laptop demo OK on LAN | Require auth + TLS before WAN |

**Never** commit `LIVEKIT_API_SECRET`, database passwords, or real LAN docs with live secrets.

---

## 5. Diagnostics and common failures

| Symptom | Likely cause | Check |
|---------|--------------|-------|
| Phone cannot reach API | Wrong `VIEWSENSE_API_BASE_URL` | Ping/curl `http://<LAN-IP>:8000/api/v1/health` from phone |
| Token OK, video black | UDP blocked or wrong `node_ip` | Firewall; `livekit.lan.yaml`; dashboard **connected** but no track |
| Token 503 `streaming_disabled` | `MEDIA_STREAMING_ENABLED=false` | `.env` |
| CORS error in dashboard | Origin not in `CORS_ORIGINS` | Browser devtools |
| Preflight `tcp_connect_failed` | LiveKit not running | Docker engine; compose up |
| `--phone-test` fails | `LIVEKIT_URL` still loopback | Change backend `LIVEKIT_URL` |

**Scripts (no Docker pull):**

```powershell
python scripts/livekit_preflight.py ws://192.168.1.119:7880
python scripts/livekit_preflight.py ws://192.168.1.119:7880 --phone-test
```

Replace IP with your Wi‑Fi address from:

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike '127.*' }
```

---

## 6. Test T17 — brief LAN drop / reconnect (manual procedure)

Roadmap links **T17** to Task **62** (network interruption). **Not executed** on audit laptop.

1. Complete Tier B in `docs/livekit-lan-deployment.md` (publisher + viewer video).
2. With stream active, disable phone Wi‑Fi **10–15 s**, re-enable same SSID.
3. Record: dashboard phase (`connected` → `disconnected` → `connected`?), time to video restore.
4. File result in `docs/architecture/viewsense-integration-test-report.md` when run.

**Pass criteria (team):** User-notifiable disconnect; reconnect without duplicate sessions leaking grants.

---

## 7. Related artifacts

| Path | Role |
|------|------|
| `docs/livekit-lan-deployment.md` | Task **14** LiveKit runbook (deep) |
| `docs/architecture/viewsense-week2-gate-report.md` | W2 gate checklist |
| `scripts/livekit_preflight.py` | TCP + minimal WS probe |
| `livekit/docker-compose.example.yml` | Server template |
| `.env.example` | Backend connectivity vars |
| `backend/tests/test_cors_policy.py` | CORS contract |
| `backend/tests/test_livekit_preflight_script.py` | Preflight **logic** unit tests (not LAN proof) |

---

## 8. Verification ladder (honest)

| Tier | What | Status (2026-11-13) |
|------|------|---------------------|
| D0 | Documentation complete | **This deliverable** |
| D1 | Preflight unit tests | **LOCAL VERIFIED** (pytest) |
| D2 | Preflight on running LiveKit | **NOT RUN** (Docker down) |
| D3 | LAN phone HTTP + token | **NOT VERIFIED** |
| D4 | LAN video + T17 reconnect | **NOT VERIFIED** |
| D5 | Remote TURN/VPN | **Not started** — team approval required |

**Task 53 status:** **DOCUMENTATION COMPLETE** — runtime connectivity **NOT VERIFIED**.  
**Task 14** remains **BLOCKED** until D3+ evidence exists.
