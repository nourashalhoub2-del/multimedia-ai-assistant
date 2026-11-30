# Physical warning diagnosis

The newer [Samsung retest report](physical-warnings-retest-report.md) supersedes
the door/sign policy and records the next round of delivery fixes. This document
retains the earlier implementation evidence.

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

Set `VIEWSENSE_DEMO_ALERT_DEBUG=1` in the launching shell to enable these lines
through the stable launcher. Its default launch remains unchanged. The
`VIEWSENSE_DEMO_CHECK_ONLY=1` branch prints the allowlisted effective settings
from an actual Python child process without loading models or reading `.env`.

The physical dashboard panel contents and whether the phone vibrated/made sound
were not supplied; they remain unobserved, not inferred from these code findings.

## After changes

* Detector `door` and `closed door` both qualify at configurable confidence 0.35
  and the launcher's area/height OR gate. Plain doors say `Door ahead.` /
  `باب أمامك.`; closure wording is reserved for `closed door`. Both use the
  existing `closed_door` event type with distinct values and one 20 s cooldown.
* Per-session approach memory lasts 3 s from the last genuine door capture. A
  recent far door can bridge to a large wall; missing detections bridge only
  after a close door. Empty frames after only a far door do not trigger warnings.
  Fallbacks never renew the memory, and session cleanup removes it.
* Wall area is configurable (`ALERT_WALL_MIN_AREA=0.40`) and requires the general
  confidence threshold. Detector publication now evaluates door/wall as well as
  occupancy warnings before OCR/embedding. It does not advance the generic
  change-alert baseline. Completed analyzed frames still evaluate signs and
  detector warnings, even with cadence-skipped OCR or semantic duplication.
* On-demand OCR now evaluates alerts after consent/current-capture checks and
  metadata persistence. English and Arabic sign keywords match case-insensitively
  at the general confidence threshold; each keyword can emit once per cooldown.
* WAV subscribes before starting, awaits completion, and always releases its
  subscription and busy state. WAV/TTS operations have a 90 s deadline;
  platform stop has a 1 s bound. Cancellation/generation checks keep obsolete
  completions from clearing newer playback. Warning speech has a separate 95 s
  dispatch deadline. Sound-stop failure cannot prevent speech. Wall events now
  use the existing obstacle vibration pattern. Busy answers retain audio priority.

## Changed files

* `backend/app/config.py`, `backend/app/main.py`: thresholds, policy wiring,
  allowlisted startup diagnostics.
* `backend/app/services/alerts/service.py`: door label/approach rules, wall gate,
  sign cooldown, early detector evaluation, content-limited frame diagnostics.
* `backend/app/services/vision/ingestion.py`: progressive detector and explicit OCR delivery.
* `backend/tests/test_proactive_alerts.py`, `backend/tests/test_physical_warnings.py`,
  `backend/tests/test_live_ocr_freshness.py`, `backend/tests/test_yolo_world_support.py`: thresholds, approach sequences,
  lifecycle/isolation, diagnostics, real launcher child, OCR-to-event regressions.
* `frontend/mobile_flutter/lib/speech/answer_playback.dart`,
  `frontend/mobile_flutter/lib/speech/proactive_alert_announcer.dart`: bounded
  playback cleanup, plain-door Arabic wording, independent sound cleanup.
* `frontend/mobile_flutter/lib/platform/warning_haptics.dart`,
  `frontend/mobile_flutter/lib/speech/warning_sounds.dart`: wall haptics and
  plain-door support in the existing tone selector.
* `frontend/mobile_flutter/test/answer_playback_test.dart`,
  `frontend/mobile_flutter/test/proactive_alerts_test.dart`: missing/error/hung
  audio, recovery, busy/idle delivery for all three warning types, Arabic door speech.
* `scripts/start-viewsense-postgres.cmd`: explicit new thresholds and opt-in debug launch.
* `docs/final-demo-checklist.md`, `docs/api-additions-2026-11.md`, this report:
  expected behavior, contract clarification, evidence and physical retest steps.

## Physical retest — needs physical test

1. Restart the stable launcher with existing local model/connection configuration,
   enhancement off, and `VIEWSENSE_DEMO_ALERT_DEBUG=1`. Confirm startup prints
   alerts true, proximity-only false, door confidence 0.35, area 0.25, height 0.7,
   wall area 0.40, general confidence 0.6, cooldown 20, CLIP probability 1.0.
2. Install/run the updated Flutter build on Samsung SM A325F. Start a fresh
   consenting session. Confirm warnings/sounds/vibration ON, phone audio volume,
   and installed TTS voices for the chosen language. Pair the dashboard and open
   Automatic warnings. Record device/build/commit and exact observed output.
3. With a stationary consenting tester, reproduce a small door view and then a
   door-filling camera view. Record label/confidence/area/height, candidate
   decisions, queued event and Flutter poll/dispatch diagnostics. A small box
   stays silent; a qualifying plain door says only `Door ahead.` with ding-dong
   and vibration. Repeat in Arabic. Only a `closed door` label describes closure.
4. Reproduce a door-to-wall label switch within 3 s. Expect the generic door
   event if no door cooldown is active; otherwise confirm a cooldown decision.
   Hold the qualifying view 30 s: door/wall events may recur after 20 s. A wall
   view after memory expiry must not create a remembered-door event.
5. Use a separate fresh session with only a plain wall: verify a qualifying
   confidence/40% box yields tick, vibration and wall speech; 39% area does not.
6. Present EXIT, STOP, خروج and توقف in separate readable views without asking
   a question. Check automatic OCR sign events and all idle delivery channels;
   hold a keyword through 20 s to verify cooldown. Then test Read text on a
   cadence-skipped capture and confirm its sign event reaches the dashboard.
7. Trigger each warning while an answer is speaking: expect vibration only and
   uninterrupted answer audio. After the answer finishes, use a fresh eligible
   event outside cooldown: expect tone plus speech. End/start the session and
   confirm the old door memory/events do not carry over.
8. Fill in the formerly missing observations: dashboard panel contents and
   actual sound/vibration/speech for each scene. Keep raw private media out of Git.

Remaining limits: synthetic tests cannot verify Samsung audio focus, vibration,
installed voices, OCR/detector outputs or polling under actual device latency.
No physical phone success is claimed.

## Validation results

Executed with existing local dependencies; no installation or download was needed.

| Check | Exact result |
|---|---|
| Backend, from `backend`: `.venv/Scripts/python.exe -m pytest -q --basetemp=.pytest-physical-full-20261130-2` | **2358 passed, 201 skipped**, 1 Starlette/AnyIO deprecation warning; 236.24 s |
| Final affected backend subset (door, alert, OCR, launcher) | **90 passed**, 1 dependency warning |
| Final DEBUG schema/privacy check after adding capture timing fields | **1 passed**, 1 dependency warning |
| Flutter, from `frontend/mobile_flutter`: `flutter test --no-pub --reporter expanded` | **256 passed**, 0 failed |
| Flutter: `flutter analyze --no-pub` | **0 errors, 0 warnings, 38 infos**; exit 1 because informational diagnostics are fatal by default |
| Dashboard, from `frontend/dashboard`: `npm test -- --run` | **141 passed in 21 files**, 0 failed |
| `git diff --check` | Passed |

The 38 remaining Flutter notices are existing source/SDK issues: 37 Material /
localization deprecations from the installed Flutter SDK and one existing
missing-braces notice at `test/camera_screen_test.dart:235`. These files/imports
were not migrated as part of this warning fix. Added playback code/tests have no
remaining analysis notices. A newer SDK migration is outside this task.

The initial full backend run exposed two prior door expectations. Final code
preserves the old closed-door dashboard message; the plain-door test now asserts
the required generic wording. The subsequent full run above passed. Skipped tests
include opt-in integration coverage and do not establish phone behavior.

Implementation commits (all local on `fix/physical-warnings`): `3f528f2` diagnosis,
`d9fc7b2` door rule, `48639f3` wall gate, `ece3d1a` OCR/progressive delivery,
`8ff5ca6` Flutter audio recovery, `acf9862` launcher verification/compatibility.
The checklist/API/report update is recorded in a separate documentation commit.
