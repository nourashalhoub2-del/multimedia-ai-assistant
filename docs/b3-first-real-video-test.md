# B3 — First real phone → dashboard video test (controlled)

| Field | Value |
|-------|--------|
| **Prerequisite** | B1 LiveKit up, B2 backend `LIVEKIT_*` aligned |
| **Safety** | Roll back `MEDIA_STREAMING_ENABLED` after the test; do **not** enable sampler or frame ingest without separate approval |
| **Not claimed until done** | UDP/ICE through Windows firewall, sustained quality |

---

## A. One-time checklist (before enabling streaming)

1. **LiveKit** (host): `viewsense-livekit` running; `node_ip` = laptop Wi‑Fi IP (**192.168.1.119** in current LAN).
2. **Backend** (repo root `.env`): `LIVEKIT_URL=ws://192.168.1.119:7880`, keys match `livekit/.env`; gates **false** until step C.
3. **Phone APK**: built with  
   `--dart-define=VIEWSENSE_API_BASE_URL=http://192.168.1.119:8000/api/v1/`
4. **Dashboard**: `frontend/dashboard/.env.local` (gitignored):

   ```env
   VITE_API_BASE_URL=http://192.168.1.119:8000/api/v1/
   ```

5. **Reachability** (laptop, no secrets):

   ```powershell
   python scripts/b3_lan_reachability.py
   python scripts/b3_validate_http.py http://127.0.0.1:8000/api/v1
   ```

   Phone: same Wi‑Fi as laptop; browser on phone optional — open `http://192.168.1.119:8000/api/v1/health`.

---

## B. Conventions (do not deviate)

| Item | Rule |
|------|------|
| Room | `assist-{session_id}` (from `POST /api/v1/sessions`) |
| Phone identity | `mobile-{session_id}` |
| Dashboard identity | `dashboard-{session_id}-{credential_id[:12]}` |
| LiveKit WebSocket URL | Always from **token response** `livekit_url` (must be LAN `ws://192.168.1.119:7880`, not `127.0.0.1`) |
| Flutter token | `POST .../livekit/token` with owner bearer, `role=publisher` |
| Dashboard token | `POST .../livekit/token` with **viewer** bearer, `role=viewer` or `operator` (Session Viewer uses `operator` for data + subscribe) |

---

## C. Enable streaming (temporary)

1. Stop uvicorn on **:8000** (keep terminal visible for logs).
2. Edit **repo root `.env`** only:

   ```env
   MEDIA_STREAMING_ENABLED=true
   ```

   Leave `LIVEKIT_FRAME_SAMPLER_ENABLED=false` and `FRAME_INGESTION_ENABLED=false`.

3. Optional (dev): `LIVEKIT_ROOM_CONTROL=livekit` so session end deletes the room (requires same `LIVEKIT_*`).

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

Open `http://localhost:5173` (or LAN URL if testing from another PC). Use backend base **`http://192.168.1.119:8000/api/v1/`**.

---

## E. Phone → publish

1. Open ViewSense on **Galaxy A22**.
2. **Camera** tab → consent: **Camera** + **Live stream** on (mic optional).
3. **Start** — app creates session, fetches publisher token, connects to LiveKit.
4. Keep session **active**; note **session ID** if you need it for dashboard (History / debug).

If token fails: check uvicorn log (redacted), `capabilities.media_streaming_enabled`, and phone can reach `192.168.1.119:8000`.

---

## F. Dashboard → view

1. On laptop (owner flow): create or reuse session — copy **session ID** and create **viewer grant** from owner app, **or** use dashboard connect form with viewer credential from phone/owner tooling.
2. Paste **session ID** + **viewer bearer** (`vs_…`) into Session Viewer → Connect.
3. When session is **active** with `live_stream` consent and streaming enabled, **Live stream** panel should reach **connected** and show video when publisher track is present.
4. Expect participant identity **`mobile-{session_id}`** in the panel (when connected).

**Evidence to capture:** screenshot of dashboard video + panel phase `connected` + uvicorn lines for `POST /livekit/token` **200** (both phone and dashboard).

---

## G. Stop and rollback

1. Phone: **Stop** session (withdraw consent / end).
2. Dashboard: disconnect or close tab.
3. Stop uvicorn.
4. Edit repo root `.env`:

   ```env
   MEDIA_STREAMING_ENABLED=false
   ```

5. Restart uvicorn; rerun `scripts/b2_validate_http.py` → token **503** `streaming_disabled`.

6. Re-sync if needed:

   ```powershell
   python scripts/sync_backend_livekit_env.py
   ```

   (Re-applies gates false while preserving LiveKit keys.)

---

## H. If video fails but tokens are 200

| Symptom | Likely cause |
|---------|----------------|
| Dashboard “Could not join the LiveKit room” | Wrong `LIVEKIT_URL`, firewall UDP, or phone on guest Wi‑Fi |
| Connected, “Waiting for publisher…” | Phone not streaming, consent off, or publisher crashed |
| Local preview only | `MEDIA_STREAMING_ENABLED=false` or streaming checkbox hidden by capabilities gate |

Do **not** modify Windows Firewall without team approval. Document UDP **50200–50300** (or your compose range) when escalating.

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
$env:LIVEKIT_URL="ws://192.168.1.119:7880"
# Set LIVEKIT_API_KEY and LIVEKIT_API_SECRET in the shell from your local untracked files (never commit).
pytest tests/integration/test_livekit_real_server.py -q -rs
```