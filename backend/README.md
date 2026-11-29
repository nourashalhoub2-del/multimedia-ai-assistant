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

### Current camera evidence

With the LiveKit sampler and frame worker enabled, a separate bounded preview
lane validates, decodes and checks capture quality at the sampling cadence,
even while detection/OCR/OpenCLIP are busy. It has one active decode and one
replaceable waiting frame, with the existing bounded session-local RGB cache.
No extra heavy model inference runs concurrently.

Current questions can use completed detection and OCR stages before embedding
and historical storage finish. Previews with pending analysis cannot establish
objects, text, absence or safety; they produce explicit uncertainty in English
or Arabic. SmolVLM uses the selected frame's pixels and evidence only, falls
back to evidence templates when the shared CPU gate is busy, and rechecks
capture freshness after waiting/generation. The 15-second capture window and
quality checks are unchanged. Full results still enter historical storage and
semantic indexing through the original ingestion path; raw previews do not.

For a Samsung retest, restart the backend normally, reconnect with a new
consented session, and sample `/api/v1/capabilities` every five seconds for two
minutes. Change scenes every ten seconds and ask Hold to Ask in both languages
at 10, 25, 40, 55, 70, 85, 100 and 115 seconds. Compare
`vision_metrics.frame_flow.newest_preview_capture_age_seconds` against
`newest_observation_capture_age_seconds`, plus `livekit.ingest_worker.preview_*`
and processing counters. Preview age should stay near the sampling cadence
while historical observations/indexing can lag. Once analysis exceeds 15
seconds, expect `current_frame_analysis_pending`, never stale labels promoted
to current. Check English/Arabic Read Text, scene changes, earlier-observation
retrieval and semantic search after processing completes. Stop camera delivery
for over 15 seconds: current evidence must expire. Withdraw camera/live-stream
consent and end the session: previews must stop and inaccessible evidence must
not be used. Backend receipt time remains the existing RTC timestamp basis;
these metrics do not certify sensor-to-server transport latency.

Completed-frame metadata stays in the RGB cache after persistence so questions
cannot lose it between a store snapshot and a cache read. For a reused frame
ID, a cached older capture cannot replace newer stored evidence; SmolVLM also
checks the cached capture timestamp before using its pixels. A pending preview
does not shadow a still-current completed detection/OCR result. A newer completed
empty result supersedes an older positive result; no labels/text move between
captures, and captures older than 15 seconds never become current at completion.

Diagnostics are process-wide, not a session heartbeat. `preview_completed` counts
returned preview jobs (including consent-skipped jobs), and worker `running`
means the worker task is alive. Compare five-second deltas with
`livekit.video_source.last_received_age_seconds`, actual publication counters,
capture ages and authenticated `GET /api/v1/sessions/{session_id}` status/consent.
Increasing ages with no new publication indicate no fresh evidence, even if
lifetime processing counts are nonzero. `vision_metrics.inference_gate` exposes
existing aggregate calls, waits and concurrency counts for contention checks.

LiveKit analysis scheduling also honors `FRAME_MIN_INTERVAL_MS` and
`FRAME_RATE_LIMIT_PER_MINUTE`. With the defaults, analysis is spaced at least
two seconds apart (30/min); preview sampling remains at one second. Admission
limits stay enforced for competing uploads and timing jitter. Worker `rejected`
and `rejection_details` now count expected rate/capacity, validation and consent
decisions separately from `failures` / `failure_details` (unexpected exceptions,
labelled by processing/storage/cache phase and exception type). `outcomes`
separates complete, partial, unavailable and duplicate results. A near-duplicate
can successfully refresh history despite not creating another observation.
Older server versions counted rate-limit rejections in `failures`; restart the
backend normally to load these changes and reset the process counters.

## T2B live-frame scheduling and manual verification

Live analysis now retains one newest waiting capture per session within the
existing global queue bound. Replacements never cancel active inference and
never evict another session's waiting work. OCR due on a replaced job transfers
to its replacement. The regular upload queue keeps its existing reject-on-full
contract. The heavy-inference gate admits blocking callers in FIFO order;
At T2B, SmolVLM used immediate busy fallback; T2B.1 below supersedes that policy.

Normal scene questions reuse current completed detection stages without waiting
for OCR/CLIP. When only a preview exists, waiting is bounded to one second and
can finish at detection publication. A substantial change in ephemeral 16x16
RGB thumbnails invalidates earlier-scene evidence before the next detector
result. This conservative pixel heuristic is not a semantic scene classifier;
similar-looking scene changes and gradual movement need phone testing. It never
changes capture times or extends the 15-second freshness window. History and
semantic retrieval retain their existing separate paths. A repeat upload of the
same capture is deduplicated; identical pixels with a newer capture timestamp
are actually reanalysed under the existing sampling/rate limits. Near-duplicate
refreshes continue to use freshly computed detection/OCR and matching RGB.

Observe `question_diagnostics` JSON lines in the backend terminal. The dedicated
`viewsense.question_diagnostics` logger contains only request/frame IDs, stage
statuses, capture ages, selection/fallback reasons and timings. It contains no
session IDs, question text, OCR text, credentials, image hashes, pixels or audio.
Normal application/access-log redaction remains unchanged. `queue_wait_ms` is
the latest admitted analysis job's queue wait for that session (not the question
request's HTTP queue time); `evidence_wait_ms` is the question's bounded wait.
`model_generation_ms` measures the provider's model-call path, excluding waiting
for the gate; it is zero when generation is not called. It includes preprocessing
inside that path and is not token-generation-only time. SmolVLM load time and
overall selection/verification time remain included in `total_question_ms`.

`GET /api/v1/capabilities` exposes `livekit.sampler`, `livekit.ingest_worker`
(including `replaced_waiting`, latest/max queue wait), and
`vision_metrics.counters` for accepted work, completed detection/OCR/embedding,
duplicate suppression, quality flags and rate rejections. `rejected_quality`
counts explicit pipeline quality rejection, whereas `quality_flagged` counts
analysed flagged inputs: an answer's quality abstention is not a rejected ingest.
Use counter deltas over measured elapsed wall time for live throughput;
`analysis_throughput_per_second` is the lifetime detection average and includes
idle time. Gate wait totals are under `inference_gate.wait_seconds_by_stage`.

Restart after stopping only the old ViewSense backend with Ctrl+C. From a normal
PowerShell terminal, start existing LiveKit without pulling images:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker compose -f .\livekit\docker-compose.yml up -d --pull never
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '1'
& $env:ComSpec /d /c 'C:\viewsense-models\backend-demo312\start-viewsense-smolvlm.cmd'
```

The three local model launchers now explicitly set the 60/min admission limit;
streaming gates remain disabled in tracked configuration. The generic
`demo_start.ps1 -Vision` is a streaming scaffold, not the full model launcher;
it does not configure OCR/Whisper/SmolVLM. Its Python helper now prefers the
existing complete demo environment. No dependencies are installed by a launcher.
The current local launchers use `10.0.0.18`; reconcile the addresses if Wi-Fi
changes. Do not enable Arabic answer certification as part of T2B.

In another terminal start the existing dashboard (`npm run dev` in
`frontend/dashboard`). Connect the rebuilt Samsung to the same Wi-Fi and begin
an explicitly consented camera/microphone session. Retest:

1. Wait for completed detection counters to increase; ask the normal scene
   question ten times, including while OCR runs. Record request IDs, selected
   capture ages, pending/fallback reasons and processing duration.
2. Hold one scene for 60 seconds. Evidence must remain current through actual
   reanalysis. Compare detection-count deltas over 10-second intervals; do not
   equate one-second sampling with one completed analysis per second.
3. Turn to a visibly different scene and ask immediately. Previous-scene labels
   must not be reported as current while the new view is pending.
4. Read a printed non-personal label using the OCR button and voice. Completed
   detection should remain available while OCR/embeddings finish. Ask a history
   question after changing scenes; old observations must retain their dates.
5. Interrupt delivery for more than 15 seconds. Old evidence must expire. Stop
   the session/withdraw consent and verify no further evidence is available.

No real-phone success is implied by the synthetic regression suite. Speech
language rejection, Samsung microphone/TTS contention and model generation
quality remain T2C work. The only speech-path change here moves lazy provider
initialization off the RTC event loop.

T2B automated evidence (2026-11-26): full backend suite 1,643 passed / 70
skipped; final focused run after the final reading/scene-retrieval and diagnostic
output refinements 252 passed. Existing Starlette/AnyIO deprecation warning only.
No Flutter/dashboard sources were modified for T2B. An offline CPU probe using
three existing generated laptop-fixture captures, real YOLO-World, bilingual
PaddleOCR and OpenCLIP completed and released providers: cold capture 16.908 s,
warm detection+embedding 0.500 s, warm detection+OCR+embedding 1.573 s. Counters
reported 3 completed detections, 2 OCR passes, 3 embeddings, and 2 semantic
duplicates. All 3 captures were actually analysed; no old capture was re-dated.
Overall throughput including cold load and sampling pacing was 0.154 captures/s.
An earlier cold probe measured 27.922 s (15.595 s in initial embedding). These
are short offline measurements, not sustained live/voice throughput or phone
verification. They demonstrate why CPU cold startup can exhaust the current
evidence window even while a camera connection remains active.

## T2B.1 repeated-session, overlay and voice-reading corrections

The earlier cache keyed RGB only by frame ID. Near-duplicate refreshes reuse a
stored observation ID but genuinely analyse a new capture. A newer capture with
cadence-skipped OCR could therefore replace the older completed OCR image and
metadata. The cache now keys by `(frame_id, captured_at)` and protects the latest
completed detection and OCR versions within the SAME eight-slot bound. Selection
also uses capture versions, so old versions cannot be classified as current just
because a newer version has the same retained ID. No old timestamps are updated
to manufacture freshness. Detection/embedding still run under the existing
sampling policy; global duplicate storage suppression remains enabled.

`observations?current=true&limit=1` is the shared current-evidence API for both
overlays. Default observations still means paginated stored history. Previously,
Flutter retained ordinary labels without capture expiry, and dashboard visibility
was measured only from arrival. Both now reject expired captures; Flutter clears
the overlay on its capture deadline, even if a poll stalls. Dashboard arrival
visibility is additionally capped by the capture deadline. A reused observation
ID with a genuinely new capture is treated as a new arrival. A successful empty
result supersedes old positives. Reading can reuse completed same-scene OCR when
new work is skipped/busy/failed, but a newer successful empty OCR result still
supersedes older text. Explicit OCR can publish from a validated ephemeral frame
before it is persisted, without regressing same-capture detection progress.

The initial real CPU session produced five grounded laptop answers but EVERY
SmolVLM call returned `inference_busy`: immediate admission loses to already
waiting background work as Whisper releases the gate. SmolVLM now has one
admitted request and a FIFO gate wait capped at two seconds. It still falls back
when busy, never overlaps heavy inference, and never cancels a running native
call. Timed-out Whisper work holds its provider slot until it really exits;
new requests return busy instead of accumulating threads/audio behind it.
Fallback after a model delay/rejection re-reads current completed captures.
Generation must still pass grounding and safety verification.

One diagnostic trace now spans Whisper and question processing. The JSON log
includes request ID, an ephemeral anonymous session reference, UTC receive time,
transcription/selection/gate/model/total timings, selected capture age, latest
stage ages, server overlay frame ID, readiness, image availability and actual
fallback reason. `model_frame_id`/`model_capture_at` identify the image actually
submitted to SmolVLM; `selected_frame_id` identifies the FINAL answer citation,
which can be a newer grounded fallback. `overlay_frame_id` is the server's
current eligible snapshot, not proof of what the phone last painted. No question
text, OCR contents, raw session UUIDs, credentials, images or audio are logged.
Live metrics include `seconds_since_completed_analysis`. Models remain reusable.

Recorded real-model evidence is in
`docs/results/t2b1-repeated-session-2026-11-26.json`; the all-busy reproduction is
in `docs/results/t2b1-before-bounded-vlm-2026-11-26.json`. The final integration
streams generated fixtures through the production sampler/worker for at least
60 wall-clock seconds and uses real local YOLO-World, bilingual PaddleOCR,
OpenCLIP, faster-whisper base and SmolVLM, with in-memory Windows synthetic
English voice. Five consecutive voice questions returned grounded laptop
answers, followed by a cup scene-change answer and an actual voice-reading
answer. The laptop model outputs were rejected (`ungrounded_object`) and the
voice-reading model output was rejected (`unsafe_or_navigation_wording`); usable
verified evidence supplied those answers. The cup answer was an accepted
`model_answer`. These fallbacks are not counted as successful generation.

The final measured stationary phase lasted 60.016 s and consumed 64.672 process
CPU-seconds (1.08 cores on average, not whole-device CPU utilization). Five voice
questions took 5.12-5.81 s; their transcriptions took about 1.93-2.20 s. Actual
model-call paths took 2.86-3.71 s across the session. Vision built once and
Whisper/SmolVLM instances were reused. Across the complete pre-cleanup run there
were 48 completed detections, 11 OCR passes, 48 embeddings, 45 near duplicates
and 28 replaced waiting frames. The lifetime detection average, including cold
setup, was 0.501/s; it is not a one-FPS guarantee. Cold setup took 16.58 s in the
final run; a separate cold-start attempt exceeded the existing 30-second input
age and correctly rejected that old capture. Never increase age limits to mask
cold loading. The sustained test warms providers before its timed phase.

Reproduce the opt-in test with the existing Python 3.12 environment:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant\backend'
$env:VIEWSENSE_REAL_REPEATED_SESSION = '1'
$env:T2B1_REPORT_PATH = 'C:\Users\HP\Desktop\multimedia-ai-assistant\tmp\t2b1-retest.json'
& 'C:\viewsense-models\backend-demo312\Scripts\python.exe' -B -m pytest -q -s tests/integration/test_repeated_live_session_real.py
```

This requires the existing local model paths and Windows System.Speech; it never
downloads assets or uses the microphone. Native CPU timing varies with load.
Generated fixtures and synthesized English do not verify Samsung capture,
WebRTC, device playback, real camera motion, detector false positives or complex
document OCR. Rebuild the Flutter app after restarting the backend/dashboard:
the phone must load the new current-observation query and expiry behaviour.
Repeat five questions, 60 s stationary viewing, a scene change and voice OCR on
the Samsung; compare diagnostic capture versions and reasons. Raw model output
remains untrusted and may still require grounded fallback.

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
