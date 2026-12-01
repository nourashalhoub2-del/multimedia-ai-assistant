# Read text, voice quality and rotation preview follow-up

Branch: `fix/checklist-round2`. The user confirmed that rotation no longer ends
the session and other features are working. Remaining physical reports: a brief
compressed preview after rotation, slow EN/AR Read text that first refuses and
later recognizes the text, and robotic speech in both languages.

## Corrections

- **OCR handoff:** Read text merged cached analysis and stored evidence, then let
  an older stored `ocr:skipped` snapshot overwrite already completed OCR for the
  exact same capture. Reuse the existing same-capture OCR retention helper during
  this merge. Capture IDs, timestamps, session scope and scene filters remain
  unchanged. The new EN/AR regression initially failed by attempting duplicate
  inference, then passed with this correction.
- **OCR in progress:** Ingestion tracks completion of its current background OCR
  stage. A reader reuses available text immediately, or briefly waits at most one
  second for that stage instead of starting another heavy inference behind it.
  Completion, failure and session teardown release the event. A busy result uses
  the existing `ocr_busy` reason; it does not claim that text is absent.
- **Phone reading flow:** Preserve the API reason code, retry pending results up
  to three times within a roughly six-second request budget, and use a localized
  pending message when necessary. Completed empty OCR still uses the existing
  uncertainty response. Explicit Read text remains separate from Describe.
- **Preview:** Recreate only the video renderer when the viewport orientation
  changes, so its old texture/aspect state is not reused in the new orientation.
  The camera track, publisher connection and owner session stay in place. A brief
  renderer initialization placeholder may remain; physical compression behavior
  is not established by widget tests.
- **Voice engine:** The phone reports Samsung as its default engine and has both
  Samsung and Google TTS installed. App diagnostics showed the generic
  `ar-language` automatic voice. Prefer the existing Google engine for both
  languages, with fallback to the installed default when a language is missing.
  No engine, voice model or other dependency is downloaded.
- **Voice continuity:** Avoid calling setLanguage again for the same active
  locale, which can reset a previously selected voice. Clear voice caches when
  the actual locale/engine changes. Keep short paragraphs together so the engine
  can carry intonation across sentences, with word-boundary chunks for longer
  text. Preserve explicit voice choices and local automatic-voice preference.

Naturalness depends on installed language/voice data. These changes cannot turn
an installed basic voice into a new neural voice. No cloud TTS service was added,
and no promise of human-like output or measured phone latency is made.

## Files changed in this phase

- `backend/app/services/vision/ingestion.py`
- `backend/tests/test_live_ocr_freshness.py`
- `backend/tests/test_livekit_dead_room_retry.py`: make the existing coordinator
  test wait by elapsed time instead of 100 zero-delay loop turns, since registry
  validation now uses a real worker thread. Assertions and retry limits remain.
- `frontend/mobile_flutter/lib/api/live_detections.dart`
- `frontend/mobile_flutter/lib/screens/camera_screen.dart`
- `frontend/mobile_flutter/lib/livekit/livekit_publisher.dart`
- `frontend/mobile_flutter/lib/speech/answer_playback.dart`
- `frontend/mobile_flutter/lib/speech/voice_selection.dart`
- `frontend/mobile_flutter/lib/l10n/app_en.arb`, `app_ar.arb`, and their three
  generated localization Dart files.
- `frontend/mobile_flutter/test/camera_b3_findings_test.dart`
- `frontend/mobile_flutter/test/round2_voice_test.dart`
- `frontend/mobile_flutter/test/arabic_tts_test.dart`
- This report. Earlier local fixes remain intact and uncommitted.

## Validation

- OCR freshness/bilingual focused backend set: **54 passed**.
- Final targeted Flutter reading/voice/camera set: **57 passed**.
- Full Flutter: **426 passed**, zero failures.
- Flutter analysis: zero errors, zero warnings, **47 SDK deprecation infos**;
  exit 1 because infos are fatal by default.
- Dashboard: **141 passed in 21 files**.
- Full backend rerun: `.venv/Scripts/python.exe -m pytest -q
  --basetemp=.pytest-read-voice-full-20261201-b`: **2,746 passed, 201 skipped**,
  zero failures; one existing Starlette/AnyIO deprecation warning; 138.44 seconds.
  The first run's sole failure was the coordinator test's zero-delay scheduling
  assumption under concurrent load, corrected with the bounded wait above.
- Offline ARM64 build: `android/gradlew.bat app:assembleDebug --offline --no-daemon`
  using the same existing caches and verified backend URL define:
  **BUILD SUCCESSFUL**, 1 minute 34 seconds. Existing Gradle/Kotlin/native warnings
  remain. No dependencies were downloaded.
- `adb -s RZ8N501MYRY install -r build/app/outputs/flutter-apk/app-debug.apk`:
  **Success** on the connected SM A515F, preserving app data/settings.
- Restarted only the verified ViewSense backend with the same stable-launcher
  settings. Health returns `status:ok`; startup completed and Uvicorn listens on
  port 8000. Ignored current logs: `.reading-voice-runtime.log` and
  `.reading-voice-runtime-error.log` in the repository root.
- `git diff --check`: passed. All changes remain local and uncommitted.
  Physical preview appearance, reading delay and voice preference still require
  the retest below; installation and tests do not prove phone behavior.

The real `.env`, excluded worktrees, secrets and private media were not edited
or staged. No dependency was installed or downloaded, and no commit/push/merge
was performed. Generated APKs and runtime logs remain ignored local artifacts.

## Phone retest

1. In the updated app start one session. Rotate portrait → landscape → portrait.
   Check the first moments of the preview; verify the same session stays active.
2. Present an English printed sign and press Read text once. It should read a
   ready result or report that reading is pending, rather than treating busy OCR
   as unreadable. Repeat with a clearly printed Arabic sign.
3. Repeat Read text after recognition is already visible. Compare time to first
   spoken word with the first attempt. Record each language separately.
4. In More settings → Voice select Automatic and use Test voice in EN and AR.
   Compare the installed voices if available. Then check a two-sentence answer
   and two consecutive readings. Confirm no unwanted voice reset or pauses
   between every sentence. No claim is made about the quality of voices that
   are absent from the phone.
5. Recheck Describe, Ask, detection boxes, warning speech/vibration and Stop.
