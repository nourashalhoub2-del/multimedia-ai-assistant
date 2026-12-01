# Start and Describe latency investigation

Branch: `fix/checklist-round2`. User reported roughly 45 seconds for Start and
Describe. Phone improvement after these changes has **not** been confirmed.

## Evidence and changes

- Both the mounted local LiveKit configuration and the running server advertised
  `10.0.0.18`; the laptop's current Wi-Fi address is `192.168.1.105`. Updated only
  `rtc.node_ip` in ignored `livekit/config/livekit.lan.yaml`, restarted the existing
  container, and verified the server now advertises `192.168.1.105`. Incorrect
  media candidates can delay WebRTC setup even when HTTP health is reachable.
  No keys were printed, regenerated or changed.
- The supplied backend log shows `Database ownership wait exceeded` during session
  end. The shared five-second ownership wait was allowed to run synchronously on
  the RTC/HTTP event loop during frame admission and coordinator validation.
  Per-frame validation now runs in a thread; asyncio worker submission stays on
  the delivery loop. Periodic coordinator checks also run in a thread. A transient
  ownership timeout is retried rather than treated as session revocation.
- A sink exception previously terminated the encoding task while the native
  video pump could continue receiving frames. The source now records a numeric
  `delivery_errors` counter and drops the failed delivery, then processes the
  next frame. Only exception type names are logged. Per-frame authorization,
  consent, identity and worker-ingestion checks remain enforced.

Changed source files:

- `backend/app/services/livekit/frame_sampler.py`
- `backend/app/services/livekit/stream_consumer.py`
- `backend/app/services/livekit/rtc_video_track.py`
- `backend/app/services/livekit/room_subscriber.py`
- `backend/tests/test_livekit_responsiveness.py`
- This report; the ignored local media configuration is not a Git change.

No Flutter UI or other frontend source was edited. No dependencies were installed
or downloaded. The real `.env` was not edited. Changes remain local; no commit,
push, merge or history rewrite was performed for this investigation.

## Measurements and validation

- Initial runtime aggregates included OCR around 30 seconds, embeddings up to
  27.6 seconds and frame queue waits up to 20.4 seconds. A later session before
  restart showed roughly 1.02 seconds of processing with 16 ms queue wait.
  These are different runtime samples, not a controlled before/after benchmark.
- An independent read-only database connection measured SELECT 1 at 0.4–0.9 ms.
  At inspection, database sessions were idle with no blockers. This does not
  explain or rule out the earlier shared-adapter contention.
- Focused tests: **31 passed**, including loop responsiveness during a scripted
  database wait, worker submission on the event-loop thread, revocation during
  that wait, recovery after a delivery timeout, and distinguishing timeout from
  revocation.
- Full backend: `.venv/Scripts/python.exe -m pytest -q
  --basetemp=.pytest-start-delay-full-20261201-a`: **2,743 passed, 201 skipped**,
  zero failures, one existing Starlette/AnyIO deprecation warning; 120.12 seconds.
- `git diff --check`: passed. Frontend suites were not rerun for these backend-only
  changes; no new phone build is required.
- Restarted only the verified ViewSense backend listener using the existing
  stable launcher and the operator's supplied local paths/options. It runs in
  the background. Ignored output logs: `.start-delay-runtime.log` and
  `.start-delay-runtime-error.log` in the repository root.
- After restart: health and capabilities return HTTP 200; detection, OCR and
  embeddings report loaded, and ingest/cleanup workers report running. Four
  idle health samples were 121, 12, 10 and 9 ms. These establish service readiness,
  not camera-start or model response latency on the phone.

## Retest and remaining limits

Stop the old phone session, return to the camera screen and tap Start once. Time
until the picture appears. Then tap Describe once and time the answer. Repeat
once in the same running backend to distinguish first-use inference from later
requests. Report both timings and any error message. Do not tap repeatedly while
the first request is pending.

Cold OCR/embedding inference may still be slow. The fixes prevent particular
event-loop stalls and silent frame-delivery shutdown; they do not establish that
every source of the reported 45-second delay has been eliminated. There is no
measured post-change phone result yet. The local media address must match the
laptop whenever its network address changes again.
