# B3 — First real phone → dashboard video test (controlled)

| Field | Value |
|-------|--------|
| **Prerequisite** | B1 LiveKit up, B2 backend `LIVEKIT_*` aligned |
| **Safety** | Roll back `MEDIA_STREAMING_ENABLED` after the test; do **not** enable sampler or frame ingest without separate approval |
| **Not claimed until done** | UDP/ICE through Windows firewall, sustained quality |

---

## Quick start (any network, no hand-editing)

`<LAN_IP>` = the laptop's Wi-Fi IPv4. The scripts auto-detect it and print the candidates
(pass `--lan-ip <LAN_IP>` to override). Run from the repo root.

0. **Docker Desktop running** (after every reboot: wait for *Engine running*) and the Windows firewall rules from section A.6 in place (one-time, team approval).
1. `python scripts/livekit_lan_setup.py` — creates `livekit/docker-compose.yml`, `livekit/config/livekit.lan.yaml` (`node_ip` = `<LAN_IP>`) and `livekit/.env` if missing (`--force` on a new network).
2. `cd livekit; docker compose up -d; cd ..`
3. `python scripts/livekit_preflight.py ws://<LAN_IP>:7880 --phone-test`
4. `python scripts/sync_backend_livekit_env.py --streaming on` — updates only the LiveKit/streaming/CORS keys in the root `.env` (and sets `LIVEKIT_ROOM_CONTROL=livekit` so the backend creates the room) and writes `frontend/dashboard/.env.local`. Ingest and sampler stay `false`.
5. Start the backend from `backend/`: `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers`
6. Phone browser: `http://<LAN_IP>:8000/api/v1/health` (type the `http://` prefix).
7. `cd frontend/mobile_flutter; flutter run -d <device> --dart-define=VIEWSENSE_API_BASE_URL=http://<LAN_IP>:8000/api/v1/`
8. On the phone: Camera → consent (Camera + Live stream) → **Start**, then **Share with dashboard** (branch `feat/flutter-viewer-grant`).
9. `cd frontend/dashboard; npm run dev` → Session Viewer → paste the **Session ID** and **viewer credential** → Connect (read them from the phone with adb, section F, without leaving the app).
10. Rollback: `python scripts/sync_backend_livekit_env.py --streaming off`, then restart uvicorn.

The sections below explain each step in detail.

---

## A. One-time checklist (before enabling streaming)

1. **LiveKit** (host): `viewsense-livekit` running; `node_ip` = laptop Wi‑Fi IP (**`<LAN_IP>`**, set by `scripts/livekit_lan_setup.py`).
2. **Backend** (repo root `.env`): `LIVEKIT_URL=ws://<LAN_IP>:7880`, keys match `livekit/.env` (`scripts/sync_backend_livekit_env.py`); gates **false** until step C.
3. **Phone APK**: built with  
   `--dart-define=VIEWSENSE_API_BASE_URL=http://<LAN_IP>:8000/api/v1/`
4. **Dashboard**: `frontend/dashboard/.env.local` (gitignored; written by `sync_backend_livekit_env.py`):

   ```env
   VITE_API_BASE_URL=http://<LAN_IP>:8000/api/v1/
   ```

5. **Reachability** (laptop, no secrets):

   ```powershell
   python scripts/b3_lan_reachability.py
   python scripts/b3_validate_http.py http://127.0.0.1:8000/api/v1
   ```

   Phone: same Wi‑Fi as laptop; browser on phone optional — open `http://<LAN_IP>:8000/api/v1/health`.

6. **Windows firewall** (one-time, team approval): inbound TCP 7880, 7881, 8000 and UDP 7881, 7882 on the **Private** profile, equivalent to the rules opened for the 2026-11-18 test (rule names are suggestions):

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

7. **Docker Desktop** must be running after every reboot before LiveKit is reachable.

---

## B. Conventions (do not deviate)

| Item | Rule |
|------|------|
| Room | `assist-{session_id}` (from `POST /api/v1/sessions`) |
| Phone identity | `mobile-{session_id}` |
| Dashboard identity | `dashboard-{session_id}-{credential_id[:12]}` |
| LiveKit WebSocket URL | Always from **token response** `livekit_url` (must be LAN `ws://<LAN_IP>:7880`, not `127.0.0.1`) |
| Flutter token | `POST .../livekit/token` with owner bearer, `role=publisher` |
| Dashboard token | `POST .../livekit/token` with **viewer** bearer, `role=viewer` or `operator` (Session Viewer uses `operator` for data + subscribe) |

---

## C. Enable streaming (temporary)

1. Stop uvicorn on **:8000** (keep terminal visible for logs).
2. Turn streaming on in the **repo root `.env`** (only the managed keys change):

   ```powershell
   python scripts/sync_backend_livekit_env.py --streaming on
   ```

   This sets `MEDIA_STREAMING_ENABLED=true` and keeps `LIVEKIT_FRAME_SAMPLER_ENABLED=false` and `FRAME_INGESTION_ENABLED=false`.

3. `--streaming on` also sets `LIVEKIT_ROOM_CONTROL=livekit`: `livekit.lan.yaml` has `room.auto_create: false`, so the backend must create the room (and deletes it when the session ends). With `none` the phone fails with `requested room does not exist`.

4. Start backend from `backend/`:

   ```powershell
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers
   ```

5. Confirm gates:

   ```powershell
   python -c "import json,urllib.request; d=json.loads(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/capabilities').read()); print(d['media_streaming_enabled'], d['livekit'])"
   ```

   Expect `True` and `configured: true`.

---

## D. Dashboard

```powershell
cd frontend/dashboard
npm run dev
```

Open `http://localhost:5173` (or LAN URL if testing from another PC). Use backend base **`http://<LAN_IP>:8000/api/v1/`**.

---

## E. Phone → publish

1. Open ViewSense on the test phone (Android, same Wi-Fi as the laptop).
2. **Camera** tab → consent: **Camera** + **Live stream** on (mic optional).
3. **Start** — app creates session, fetches publisher token, connects to LiveKit.
4. Keep session **active**; tap **Share with dashboard** to get the **Session ID** and a **viewer credential** (branch `feat/flutter-viewer-grant`).

If token fails: check uvicorn log (redacted), `capabilities.media_streaming_enabled`, and phone can reach `<LAN_IP>:8000`.

---

## F. Dashboard → view

1. On laptop (owner flow): create or reuse session — copy **session ID** and create **viewer grant** from owner app, **or** use dashboard connect form with viewer credential from phone/owner tooling.
2. Paste **session ID** + **viewer bearer** (`vs_…`) into Session Viewer → Connect.
3. When session is **active** with `live_stream` consent and streaming enabled, **Live stream** panel should reach **connected** and show video when publisher track is present.
4. Expect participant identity **`mobile-{session_id}`** in the panel (when connected).

### Reading the Session ID and viewer credential from the phone (adb, no app switch)

Leaving the app ends a streaming session, so copy/paste via a messaging app does not work.
With the **Share with dashboard** dialog open on the phone and USB debugging on:

```powershell
adb shell uiautomator dump /sdcard/viewsense_ui.xml
adb pull /sdcard/viewsense_ui.xml "$env:TEMP\viewsense_ui.xml"
$ui = Get-Content -Raw "$env:TEMP\viewsense_ui.xml"
[regex]::Matches($ui, '[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}') | Select-Object -First 1 -ExpandProperty Value   # Session ID
[regex]::Matches($ui, 'vs_[A-Za-z0-9_-]+') | Select-Object -First 1 -ExpandProperty Value                                               # viewer credential
# The dump contains the live credential: delete both copies afterwards.
adb shell rm /sdcard/viewsense_ui.xml
Remove-Item "$env:TEMP\viewsense_ui.xml"
```

Never paste the credential into chat, tickets or commits; it expires with the grant.

**Evidence to capture:** screenshot of dashboard video + panel phase `connected` + uvicorn lines for `POST /livekit/token` **200** (both phone and dashboard).

---

## G. Stop and rollback

1. Phone: **Stop** session (withdraw consent / end).
2. Dashboard: disconnect or close tab.
3. Stop uvicorn.
4. Turn streaming off in the repo root `.env`:

   ```powershell
   python scripts/sync_backend_livekit_env.py --streaming off
   ```

5. Restart uvicorn; rerun `scripts/b2_validate_http.py` → token **503** `streaming_disabled`.

6. The default (`--streaming off`) is safe to re-run at any time: it keeps your other `.env` lines and LiveKit keys.

---

## H. If video fails but tokens are 200

| Symptom | Likely cause | Fix |
|---------|----------------|-----|
| Dashboard “Could not join the LiveKit room” | Wrong `LIVEKIT_URL`, firewall UDP, or phone on guest Wi‑Fi | Re-run `sync_backend_livekit_env.py`; check UDP 7881, 7882; same Wi-Fi |
| Connected, “Waiting for publisher…” | Phone not streaming, consent off, or publisher crashed | Check Live stream consent and that the phone shows the live indicator |
| Local preview only | `MEDIA_STREAMING_ENABLED=false` or streaming checkbox hidden by capabilities gate | `sync_backend_livekit_env.py --streaming on`, restart uvicorn |
| LiveKit / phone: `requested room does not exist` | `LIVEKIT_ROOM_CONTROL=none` while `livekit.lan.yaml` has `room.auto_create: false`, so nobody creates the room | `python scripts/sync_backend_livekit_env.py --streaming on` (sets `LIVEKIT_ROOM_CONTROL=livekit`), restart uvicorn, then start a **new** session on the phone |
| After a reboot: `docker compose` pipe error / preflight cannot reach `:7880` | Docker Desktop is not running (it does not always start with Windows) | Start Docker Desktop and wait for **Engine running**; the container (`restart: unless-stopped`) comes back by itself, otherwise `cd livekit; docker compose up -d` |
| `docker compose up`: `ports are not available: ... 50083` (UDP) | Old compose maps the UDP range `50000-50100`, which Windows reserves | Use the current example: single UDP port 7882 (`rtc.udp_port`). Regenerate with `python scripts/livekit_lan_setup.py --force`, then `docker compose up -d` |
| Phone opens a Google search instead of the backend | The browser treated `<LAN_IP>:8000/...` as a search term | Type the full URL with the `http://` prefix in the address bar: `http://<LAN_IP>:8000/api/v1/health` |
| Worked yesterday, fails on a new network | `<LAN_IP>` changed | `python scripts/livekit_lan_setup.py --force`, restart LiveKit, `python scripts/sync_backend_livekit_env.py --streaming on`, rebuild the app with the new `--dart-define` |

Do **not** modify Windows Firewall without team approval. Ports to request: **TCP 7880, 7881; UDP 7881, 7882**.

---

## I. Automated prep (this repo, streaming still false on disk)

```powershell
cd backend
pytest tests/test_b3_cross_stack_conventions.py -q
cd ../frontend/dashboard
npm test -- --run
```

Tier A (optional, real LiveKit, synthetic participants only):

```powershell
cd backend
$env:LIVEKIT_INTEGRATION="1"
$env:LIVEKIT_URL="ws://<LAN_IP>:7880"
# Set LIVEKIT_API_KEY and LIVEKIT_API_SECRET in the shell from your local untracked files (never commit).
pytest tests/integration/test_livekit_real_server.py -q -rs
```