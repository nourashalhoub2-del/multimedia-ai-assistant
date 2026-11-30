# Physical warning diagnosis

Branch: `fix/physical-warnings`. All phone outcomes below remain **needs physical test**.
The supplied Samsung results are user observations, not reproduced here.

## Before changes

* Launcher: `scripts/start-viewsense-postgres.cmd` sets proactive alerts true,
  proximity-only false, door area 0.25 / height 0.7, cooldown 20 s, CLIP door
  probability 1.0, then starts Uvicorn in that same environment. Startup now logs
  only an explicit allowlist of effective settings, never the complete Settings.
* LiveKit sampler passes `run_ocr` according to cadence into ingestion. Progressive
  detection publication evaluates obstacle proximity early. Completed stored frames
  call `observe`; semantic duplicates call `observe_door`, which delegates to
  `observe` in the launcher's full warning mode. OCR-skipped frames still evaluate
  detector warnings. Identical captures with new timestamps are analyzed again.
* Door: only `closed door` at confidence 0.50 qualified. The observed plain `door`
  at 0.43 failed the label and confidence checks. No approach memory existed.
* Wall: area threshold was 0.60, versus the phone tone helper's 0.40. An observed
  wall without its confidence/geometry cannot establish which gate rejected it.
* Signs: cadence OCR reaches `observe`, including semantic duplicates. Explicit
  Read text refreshed/persisted OCR but never evaluated alerts. Thus reading EXIT
  on demand did not prove that automatic OCR had supplied EXIT to alerts.
* Delivery: GET alerts returns queued events and enabled state; dashboard displays
  them. Flutter polls immediately on streaming start, then every 2 s, and honors
  the response's enabled flag. The owner-only preferences PUT changes that flag;
  the backend default and all three Flutter warning toggles are ON.
* Audio: WAV set `_playing=true` before playback, subscribed to completion only
  after play, and never reset on play error or missing completion. TTS had a
  finally reset but no deadline for a never-completing platform call. A stuck
  flag suppresses warning audio while allowing haptics. Wall had no haptic mapping.

## Diagnostics

`app.services.alerts.service` DEBUG logs `proactive_alert_frame` with JSON fields:
labels, confidence, box area/height, size/confidence/label gate checks, recognized
sign keywords, candidates, emitted/cooldown/disabled decisions. No pixels, OCR
lines, credentials or full settings are logged. Enable that logger at DEBUG to
trace a capture alongside the polling diagnostics on Flutter.

The physical dashboard panel contents and whether the phone vibrated/made sound
were not supplied; they remain unobserved, not inferred from these code findings.
