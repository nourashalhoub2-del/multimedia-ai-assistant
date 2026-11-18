# Backend (Member 3 — FastAPI)

## Setup

From the repository root:

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy ..\.env.example ..\.env
```

## Run

```bash
cd backend
.venv\Scripts\activate
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000 --no-proxy-headers
```

`--no-proxy-headers` is required unless the API sits behind a trusted reverse proxy. Otherwise uvicorn
lets trusted peers (default `127.0.0.1`) set the client address used by the `POST /sessions` rate
limit through `X-Forwarded-For`. Behind a proxy, use `--forwarded-allow-ips=<proxy address>` instead.
Run a single worker: sessions, rate limits and cleanup are in-process.

- Health: http://127.0.0.1:8000/api/v1/health  
- OpenAPI: http://127.0.0.1:8000/docs  

### Session authentication

All session-scoped routes (`/questions`, `/frames`, `/history`, `/livekit/token`, `/sessions/{id}/...`)
require `Authorization: Bearer <token>` from `POST /api/v1/sessions` (owner) or a viewer grant.
See `docs/session-auth-contract.md`. `SESSION_AUTH_MODE=legacy` restores v0.1 unauthenticated
behaviour for questions/frames/history in local development only. It also requires
`SESSION_AUTH_LEGACY_ACK=local-development-only-no-auth`, never issues LiveKit tokens, and the app
refuses to start with it outside `APP_ENV=development|test`.

`MEDIA_STREAMING_ENABLED=false` (default) makes `POST /api/v1/livekit/token` return
`503 streaming_disabled`. Setting it to `true` is refused outside `APP_ENV=development|test`.

### Database migrations

`database/migrations/*.sql` are additive and idempotent (see `docs/session-persistence-retention-plan.md`).
`tests/test_migrations_static.py` rejects destructive statements. Migrations are not yet applied by the app.

Dry-run verification (parses and plans only; never connects to a database):

```bash
cd backend
python -m app.db.migration_verifier          # human-readable plan, exit 1 on any violation
python -m app.db.migration_verifier --json   # machine-readable report
```

A passing dry run is **not** evidence that the SQL runs on PostgreSQL.

Migration runner (plain SQL + LF-normalized checksums):

```bash
python -m app.db.migrate --dry-run   # plan only; no connection
python -m app.db.migrate --apply     # requires DATABASE_URL + psycopg (see database/README.md)
```

PostgreSQL integration tests:

```bash
# TEST_DATABASE_URL set; Docker harness running (database/README.md)
python -m pytest tests/integration/postgresql -m postgresql
```

### LiveKit room control (server-side disconnection; NOT verified against a real server)

`LIVEKIT_ROOM_CONTROL=none` (default) makes no network calls. `LIVEKIT_ROOM_CONTROL=livekit` enables the
real controller: on session end or media-consent withdrawal it deletes room `assist-{session_id}`, and it
creates the room before issuing a LiveKit token. It is refused outside `APP_ENV=development|test` and needs
`LIVEKIT_URL`/`LIVEKIT_API_KEY`/`LIVEKIT_API_SECRET`. Optional tuning: `LIVEKIT_ROOM_CONTROL_TIMEOUT_SECONDS`
(5), `LIVEKIT_ROOM_CONTROL_RETRY_INTERVAL_SECONDS` (30), `LIVEKIT_ROOM_CONTROL_MAX_PENDING` (1000).
Each media-consent withdrawal moves the session to a new room generation (`assist-{id}-g{n}`), so pre-withdrawal
LiveKit tokens cannot join the current room (`docs/livekit-room-generation-design.md`).
The LiveKit server must run with `room.auto_create: false`. See `docs/livekit-room-control-design.md`;
room revocation is unverified until §7 there passes on a self-hosted server.

### Testing with the Flutter app on a physical device (development only)

The phone cannot reach `127.0.0.1`. Bind to the laptop's LAN address, for example
`--host 0.0.0.0 --no-proxy-headers`, and set `VIEWSENSE_API_BASE_URL=http://<laptop-LAN-IP>:8000/api/v1`.
This sends bearer credentials over cleartext HTTP on the LAN: use a trusted network only, and use HTTPS
for any non-local deployment (contract D19).
`SESSION_REGISTRY_BACKEND=postgres` is refused at startup until the PostgreSQL registry is
approved, implemented and verified. Sessions are in memory: run a single uvicorn worker.

### LiveKit token (optional until configured)

Set `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and `LIVEKIT_URL` in `.env`.  
`POST /api/v1/livekit/token` returns **503** when any are missing (no placeholder JWTs).  
With a session credential, the room (`assist-{session_id}`) and participant identity are always derived by the server; publisher tokens require camera + live-stream consent.

## Optional features (all off by default; development/test only)

| Feature | Enable | Notes |
|---|---|---|
| Frame upload `POST /api/v1/sessions/{id}/frames` | `FRAME_INGESTION_ENABLED=true` | Owner-only, camera consent; see `docs/frame-ingestion-contract.md` |
| Object detection / OCR | `VISION_DETECTOR=yolo_onnx` + `VISION_DETECTOR_MODEL_PATH`; `VISION_OCR=paddleocr` + model dirs | Absolute local paths; missing files fail startup. See `docs/vision-model-setup.md` |
| Voice questions `POST /api/v1/sessions/{id}/voice-questions` | `VOICE_QUESTIONS_ENABLED=true`, `STT_PROVIDER`, `TTS_PROVIDER` | Microphone consent; audio never stored |
| Grounded answers (en/ar) | `VLM_PROVIDER=grounded` | Deterministic, evidence-only |

`GET /api/v1/capabilities` reports what is actually configured and loaded.
Session IDs and credentials are redacted from access logs (`ACCESS_LOG_REDACTION=true`);
clients never receive tracebacks.

## Tests

```bash
cd backend
.venv\Scripts\activate
pytest -v
```

The suite is hermetic (`tests/hermetic_env.py`):

- it reads `.env.example` only, never your repo-root `.env`;
- it clears settings variables exported in your shell, except model paths and directories.

So your local streaming/LiveKit setup cannot change test results. Set `VIEWSENSE_TEST_USE_DOTENV=1` to read the root `.env` for the local B3 cross-stack checks.
