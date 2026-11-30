# Samsung warning retest follow-up

Branch: `fix/physical-warnings`. All new phone outcomes remain **needs physical test**.
The two named log files were unavailable; the user explicitly authorized continuing
from code. No conclusion below attributes the observed 17:50:23 event to an unseen
log entry. The supplied Samsung observations are user-reported evidence.

## Delivery finding and fix

The dashboard event proves backend emission, not phone receipt or output. Code
inspection found a reproducible delivery defect: camera startup awaited
`PUT /sessions/{id}/alerts/preferences` before starting the alert poller. A pending
PUT therefore prevented every warning GET. A widget regression leaves that PUT
pending and verifies that GET runs immediately with `after_seq=0` after the fix.

The poller also had an unbounded in-flight guard if its fetch never completed.
A 10 s GET deadline now releases it for retry without advancing the cursor. A
regression checks that the next successful request still uses the previous cursor.
Late capability arrival can start polling for the active owner, without resetting
an already-running owner's cursor.

Other links checked:

* `announce` is parsed as a JSON boolean and preserved. The response's `enabled`
  flag gates dispatch; server-disabled batches are consumed without output.
* The poller starts at cursor zero, advances only on a successful response and
  retains the cursor after timeout. The HTTP→parser→poller→announcer regression
  verifies one tone, vibration and speech, then an empty next page with cursor one.
* Warnings/sounds/vibration default ON. Local disabled/inactive dispatch decisions
  and per-alert `type`/`announce` receipt are now logged.
* Busy answer/recording guards preserve haptics and suppress warning audio. A busy
  flag alone cannot explain missing haptics when vibration is enabled. Existing
  playback error/deadline recovery remains covered by tests.
* Android declares the vibration permission; channel and native pattern names
  match. Native failures are isolated and logged by exception class. Actual
  Samsung vibration/audio-focus/voice availability still requires device evidence.
* The diagnostics function was a no-op. It now uses one `debugPrint` sink for
  counts, flags, event types, platform states and fixed reasons. No identifiers,
  credentials, messages, OCR lines, audio or pixels are logged. The privacy guard
  permits logging only in that sink; a runtime test checks sensitive data absence.
* The launcher now accepts the user's `ALERT_DEBUG=1` alias as well as
  `VIEWSENSE_DEMO_ALERT_DEBUG=1`.

Settings adds **Test warning / تنبيه تجريبي**. It invokes the same announcer method
and output channels as automatic warnings, requires no backend/session, and uses
shared answer playback in the app shell. It deliberately tests output regardless
of warning preference toggles while still honoring busy audio priority. EN/AR
widget tests assert door tone, haptic output request and localized speech
with mocked platform outputs. No phone hardware success is inferred from them.

## Rule changes

* `door`, `closed door`, `open door` at confidence ≥0.35 are candidates. Existing
  OpenCLIP receives only the normalized detection rectangle, using its local
  provider and shared bounded inference machinery. No model/assets are downloaded.
  Synthetic colored fixtures assert exact crop bytes/dimensions and
  closed/open/unsure outcomes, conflicts, small margins and repeated capture caching.
* Area ≥0.08 below the close gate produces spoken information, with no warning
  channels. Area ≥0.25 OR height ≥0.7 plus closed yields a warning; open yields
  information; unsure yields a generic door warning. Small nonzero crop margins
  use “Possibly …” / “ربما …”. Information and warnings have separate cooldown
  keys. The existing event type carries explicit value, severity and uncertainty.
* Whole-frame CLIP guessing and the earlier remembered-door description are
  removed from active policy. A recent genuine large door/wall followed within
  3 s by empty blurry/dark capture instead produces `camera_blocked`:
  “Something very close to the camera.” / “شيء قريب جداً من الكاميرا.” with
  tone/vibration. Random poor frames do not warn. Poor frames do not renew memory;
  session teardown clears it. The 20 s cooldown remains.
* `ALERT_WALL_MIN_CONFIDENCE=0.35`, `ALERT_WALL_MIN_AREA=0.40`. Wall scores no
  longer depend on the general object threshold. These walls seed the same short memory.
* `ALERT_SIGN_MIN_CONFIDENCE=0.5`. Whole-token Latin matching allows one edit for
  words of length ≥4: FXIT/EX1T/GEXIT/EXITS → EXIT, ST0P → STOP. TEXT and long
  embedded words are rejected. WC matches exactly. Arabic matches exactly after
  diacritics/tatweel removal. Events/logs use canonical keywords. Cadence and
  on-demand OCR feed this policy; the separate Read text display filter does not
  discard sign candidates before alert evaluation.

## Changed files

* Backend policy/config/wiring: `backend/app/config.py`, `backend/app/main.py`,
  `backend/app/schemas/alerts.py`, `backend/app/services/alerts/service.py`,
  `backend/app/services/alerts/door.py`, new `backend/app/services/alerts/signs.py`.
* Ingestion/inference: `backend/app/services/vision/ingestion.py`,
  `backend/app/services/vision/pipeline.py`. Crop work runs outside the ingestion
  mutex and checks consent again before emission. Duplicate/progressive paths
  pass current pixels; no crop is persisted.
* Backend regressions: new `backend/tests/test_warning_retest.py`, plus
  `test_proactive_alerts.py`, `test_physical_warnings.py`, `test_live_ocr_freshness.py`,
  `test_image_similarity_ingest.py`, `test_yolo_world_support.py` under that directory.
* Flutter delivery: `frontend/mobile_flutter/lib/api/proactive_alert_poller.dart`,
  `api/session_data_client.dart`, `diagnostics/warning_diagnostics.dart`,
  `screens/camera_screen.dart`, `screens/settings_screen.dart`,
  `navigation/app_shell.dart`, `speech/proactive_alert_announcer.dart`,
  `speech/warning_sounds.dart`, `platform/warning_haptics.dart`.
  `widgets/proactive_alert_banner.dart` labels spoken information separately from warnings.
* Flutter EN/AR ARB files and their generated localization Dart files under
  `frontend/mobile_flutter/lib/l10n/`; tests `proactive_alerts_test.dart`,
  `camera_screen_test.dart`, `capabilities_test.dart`, `privacy_static_test.dart`.
* Dashboard contract/display: `frontend/dashboard/src/api/client.ts`,
  `frontend/dashboard/src/components/AlertsPanel.tsx`.
* Launcher: `scripts/start-viewsense-postgres.cmd`. Documentation: this report,
  prior report's follow-up link, `docs/api-additions-2026-11.md`,
  `docs/final-demo-checklist.md`.

## Phone retest steps — needs physical test

1. Install the new Flutter build, select English, leave the app idle and tap
   Settings → Test warning. Record tone, vibration and the exact spoken words
   separately. Repeat in Arabic. This isolates local output from backend delivery.
2. Restart the stable launcher with existing local configuration and
   `ALERT_DEBUG=1`. Check effective door info/close gates, wall confidence 0.35,
   sign confidence 0.5 and cooldown 20 s in the allowlisted startup lines.
3. Start a fresh consenting session and pair the dashboard. Check phone lines
   `capabilities alerts=true`, `poll_started`, successful `poll events=… enabled=true`,
   each `received type=… announce=true`, and `dispatch played` or a specific
   suppression/failure reason. Match them to the dashboard event and server frame
   decision. Do not assume an announced dashboard event was played by the phone.
4. With stationary test scenes, compare medium and large door boxes using closed
   and open examples. Record the crop-derived state and actual wording. Medium
   and open cases use speech without warning channels; close closed/unsure cases
   use the corresponding warning. Repeat EN/AR and check the 20 s cooldown.
5. Recreate the reported large-door/wall → blurry/dark empty-capture sequence.
   Confirm the generic camera warning within the short memory window. Also test
   poor frames in a fresh session with no earlier large object: expect no warning.
6. Test wall detections around confidence 0.35 and area 40%; record actual detector
   output. A plain empty wall image without qualifying detections or recent memory
   does not by itself establish a wall event.
7. Present controlled EXIT/STOP/WC and Arabic sign examples. Verify canonical
   events for the specified OCR variants at confidence ≥0.5, no event for TEXT or
   longer embedded tokens, and on-demand Read text/cadence delivery. Test once per
   keyword cooldown; check output channels separately.
8. During an answer, trigger a warning: retain answer audio and allow haptics.
   Once idle, trigger a fresh eligible event outside cooldown and verify speech.
   End/start the session to verify memory and cursors reset.

For a focused local phone log in PowerShell, use:

```powershell
adb logcat -v time | Select-String '\[warnings\]' | Tee-Object -FilePath "$env:TEMP\phone-warnings-log.txt"
```

Stop capture with Ctrl+C. Keep logs outside Git. The missing earlier logs and
unverified Samsung hardware behavior remain the limits of this diagnosis.

## Validation

All commands use existing installed dependencies. No dependencies/models were
installed or downloaded, and the real `.env` was not edited.

| Check | Result |
|---|---|
| From `backend`: `.venv/Scripts/python.exe -m pytest -q --basetemp=.pytest-retest-full-20261130-1` | **2398 passed, 201 skipped**, one Starlette/AnyIO dependency deprecation warning; 231.31 s |
| Affected backend subset after the final sign/OCR changes | **135 passed**, one dependency warning |
| From `frontend/mobile_flutter`: `flutter test --no-pub --reporter expanded` | **269 passed**, 0 failed; 54 s |
| `flutter analyze --no-pub` | **0 errors, 0 warnings, 38 infos**; exit 1 because infos are fatal by default |
| From `frontend/dashboard`: `npm test -- --run` | **141 passed in 21 files**, 0 failed |

The first Flutter full run exposed four Settings test taps that needed scrolling
after the new button, plus the static guard's former unconditional ban on logging.
The helper now scrolls to Advanced. The guard permits only the requested warning
sink, with runtime checks that output excludes credentials/session IDs/spoken text.
The final full run above includes the localized information-banner checks and passed.
The remaining analysis notices are 37 existing installed-SDK Material/localization
deprecations and one pre-existing missing-braces notice in the image-storage camera
test. Added warning code introduces no analysis notices. `git diff --check` passed.

Task commits so far: `b426e62` delivery/self-test, `ddcf401` door crops/information,
`2ae97b3` degraded empty frames, `f86a637` wall confidence, `0a29fe2` sign matching.
Validation/UI follow-ups and this report are separate local commits; nothing is pushed.
