# LiveKit Real-Server Test Plan (synthetic only)

| Field | Value |
|-------|-------|
| **Status** | **Prepared, NOT RUN.** It is blocked on explicit approval to start Docker and pull a LiveKit server image. |
| **Date** | 2026-11-10 |
| **Owner** | Member 3 (backend) |
| **Tests** | `backend/tests/integration/test_livekit_real_server.py` (11 tests, skipped unless `LIVEKIT_INTEGRATION=1`) |
| **Server config** | `backend/tests/integration/livekit-server.test.yaml` (`room.auto_create: false`, no recording, egress or webhooks) |

## 1. Rules

- **Synthetic only.** No camera, microphone, recordings or user media.
  - Tier B checks that a joined participant publishes **no** tracks; any published track fails the test.
- **Self-hosted only.** The suite refuses any `LIVEKIT_URL` that is not loopback, `localhost` or a private IP, before it makes any network call.
- **No secrets in git.**
  - The API key and secret come from an untracked `.env`.
  - The server gets them through `LIVEKIT_KEYS`, never from the YAML file.
  - Tokens and room names are never printed.
- **Scope of the streaming flag.** `MEDIA_STREAMING_ENABLED=true` is set **inside the test process only**, via monkeypatch. The shipped default stays `false`.

## 2. Setup (run only after approval)

These commands are not run yet. Before running them, confirm:
- the image tag (the size estimate is about 0.1–0.2 GB);
- the host ports.

```text
# 1. untracked .env (never committed)
LIVEKIT_URL=ws://127.0.0.1:7880
LIVEKIT_API_KEY=<dev key>
LIVEKIT_API_SECRET=<dev secret, >= 32 chars>

# 2. server: loopback-only port mapping, approved tag pinned
docker run --rm --name viewsense-livekit-test \
  -p 127.0.0.1:7880:7880 -p 127.0.0.1:7881:7881 -p 127.0.0.1:50000-50020:50000-50020/udp \
  -e LIVEKIT_KEYS="<dev key>: <dev secret>" \
  -v "<repo>/backend/tests/integration/livekit-server.test.yaml:/etc/livekit.yaml:ro" \
  livekit/livekit-server:<approved tag> --config /etc/livekit.yaml

# 3. tests (from backend/, with the .env values exported)
LIVEKIT_INTEGRATION=1 python -m pytest -q tests/integration -rs
```

Do **not** use `--dev` mode: it uses well-known credentials.

## 3. What each test proves

### Tier A (installed packages only)

| Test | Proves | Open question it settles |
|---|---|---|
| A1 | The server is reachable with the configured credentials | — |
| A2 | A wrong secret is classified `unauthenticated` and queued | Real Twirp error code |
| A3 | Delete of a missing room counts as success, and create is idempotent | Real `NOT_FOUND` / `ALREADY_EXISTS` behaviour |
| A4 | A token for a non-existent room is refused | **C1: `auto_create: false` is in effect** |
| A5 | Backend `/end` deletes the room (with `max_participants` = 1 + viewer grants), and the old token is refused afterwards | D6 (room part) |
| A6 | A withdrawal moves the session to `-g1`; g0 stays deleted; old owner and viewer tokens are refused | **D21** |
| A7 | Ending one session never touches another session's room | Isolation |
| A8 | A close that failed during an outage is retried, and the room is never re-opened | Retry and tombstone |
| A9 (opt-in, ~2 min) | Records how long after `exp` the server still admits a token | **D20 TTL** (clock-skew leeway) |

**Assumption to confirm:** A4–A6 use the server's `/rtc/validate` signalling pre-check (path configurable with `LIVEKIT_VALIDATE_PATH`). If the approved server version does not check room existence there, A4 will fail. That would be a test finding, not a pass. Tier B is then the authoritative evidence.

### Tier B (a real synthetic participant)

Tier B requires `LIVEKIT_JOIN_CMD`, a command template containing `{url}` and `{token}`, for an approved join client such as the LiveKit CLI. That client is not installed, and installing it needs approval. Its flags must be confirmed against the approved CLI version, and it must not publish media.

| Test | Proves |
|---|---|
| B1 | `/end` disconnects a connected participant, and the room disappears |
| B2 | A withdrawal disconnects a connected viewer, and the old viewer token cannot reach the new generation after a re-grant |

## 4. Mapping to earlier verification lists

| Earlier list | Checks | Covered by |
|---|---|---|
| `livekit-room-control-design.md` §7 | 1 | Config template |
| | 2–3 | A5, B1 |
| | 4 | A6, B2 |
| | 5 | A8; also a manual server stop/start |
| | 6 | A2 |
| | 7 | A7 |
| `livekit-room-generation-design.md` §7 | 8 | A6, B2 |
| | 9 | A9 |
| | 10 | A6, A7 |

## 5. Not covered (state this in any report)

- **Restart:** pending closes are lost when the backend restarts (G4).
- **Networking:** TURN/UDP traversal and real devices; the Samsung A51 test is separate.
- **Media quality:** adaptive bitrate, simulcast and packet loss (target-workflow step 7).
- **Persistence:** PostgreSQL. It stays **NOT VERIFIED** until migrations and integration tests run on a real database.
