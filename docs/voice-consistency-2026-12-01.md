# Consistent speech and response-delay follow-up

Work performed on `feat/dashboard-redesign` with the user's explicit approval.
The dashboard redesign and helper-message delivery/acknowledgement remain in place.
No dependencies were added or downloaded, and the real `.env` was not edited.

## Findings and changes

- The camera's voice-question controller created a second `AnswerPlayback` with
  no link to the voice selected in Settings. Questions could also request server
  speech, while Describe, Read text and helper messages used phone speech. The
  mobile controller now shares the Settings-aware player and requests
  `speak=false` from the existing voice-question endpoint. It uses the answer's
  language and spoken text locally. Other controller callers retain the existing
  server-audio default.
- Repeated submits while a question is already in flight are ignored. The
  question remains audio-busy through the handoff from the answer response to
  local speech, so queued helper/warning speech does not start in that gap.
- Android's TTS plugin returns `0` when `stop` cancels a pending utterance. The
  old code treated that as voice failure, blacklisted the selected voice and
  restarted the text with the default voice. Cancelled generations now return
  without retrying. Actual selection/playback failures are reported instead of
  silently repeating the answer with another voice.
- The camera remains mounted when Settings is visible. Automatic object speech
  now requires the Assist tab, and warning/helper speech waits while another tab
  owns audio. Entering Settings stops ongoing camera speech without ending the
  session. Late Read text, Describe and question results cannot interrupt a
  Settings preview. Helper messages still arrive, appear as cards and receive
  delivery acknowledgements; queued speech resumes on returning to Assist,
  subject to the existing queue size and freshness limits.
- Content-free timing logs distinguish `voice_answer_ready`, `describe_ready`,
  `read_text_ready` and `tts_ready`. These report elapsed milliseconds and fixed
  flags/counts, never question text, OCR text, image pixels or credentials.
- Voice is now a main Settings card immediately after Language, outside More
  settings. This narrow UI change addresses repeated reports that Voice looked
  removed after reopening the app. Its existing controls are reused.

## Files

- `frontend/mobile_flutter/lib/screens/camera_screen.dart`
- `frontend/mobile_flutter/lib/screens/settings_screen.dart`
- `frontend/mobile_flutter/lib/speech/answer_playback.dart`
- `frontend/mobile_flutter/lib/speech/voice_question_controller.dart`
- `frontend/mobile_flutter/test/camera_b3_findings_test.dart`
- `frontend/mobile_flutter/test/round2_voice_test.dart`
- `frontend/mobile_flutter/test/voice_question_controller_test.dart`
- This report.

## Validation

- Focused speech, camera and helper-message tests: **83 passed**.
- Final full Flutter suite (`flutter test --no-pub`): **441 passed**.
- Dashboard (`npm test`): **184 passed, 24 files**.
- Full backend (`.venv/Scripts/python.exe -m pytest -q
  --basetemp=.pytest-voice-consistency-20261201-1`): **2,750 passed,
  201 skipped**, one existing Starlette/AnyIO deprecation warning.
- Final Flutter analysis: **0 errors, 0 warnings, 48 SDK deprecation infos**.
  Analysis reports a nonzero exit for these infos; no unrelated SDK migration
  was performed.
- Final offline ARM64 debug build including the visible Voice card:
  **BUILD SUCCESSFUL**, 2m 32s. Built with the
  new-house backend address `http://192.168.10.169:8000/api/v1/`.
- Installed with `adb install -r` and reopened on the connected SM A515F. The
  installed APK SHA-256 matches the local tested build. Backend health reports
  `status=ok`. This verifies installation/connectivity at the laptop, not
  successful phone image analysis or subjective voice quality.
- The user performed a phone attempt. Before the backend restart, Describe hit
  its six-second deadline twice, with no answer; TTS preparation took 1,570 ms
  cold and 17 ms on the next attempt. Basic HTTP health was verified directly
  from the phone as 200 OK (a failed ICMP ping was not treated as HTTP failure).
- Restarted only the verified backend from this repository, with process-local
  launcher settings and ignored `.voice-consistency-runtime*.log` diagnostics.
  The first observed OCR took 19,707 ms; OpenCLIP cold loading exceeded the
  inference deadline, held the shared heavy-inference gate and saturated the
  bounded executor. Subsequent detection calls timed out while that work
  remained active. A question answered in 1,156 ms but its last completed
  detection was 33 seconds old; this did not establish current recognition.
- After the local model loaded, observed detector runs took 186–266 ms and
  recent captures were approximately 0.3–1.1 seconds old. A phone Describe
  completed in 1,310 ms with some answer content; this may include appearance
  information and does not prove object recognition. Recent frames were marked
  blurry with zero detections. A steady, well-lit-object retest is pending.
- Cold model loading remains a limitation after restarting the backend. Keep
  the now-warmed backend running for the exam rehearsal; these voice changes do
  not make a cold model load instantaneous. Subjective voice consistency and
  actual object recognition still require the user's confirmation.

## Phone retest

1. Open Settings → Voice (directly below Language), select Automatic or one
   installed voice, then Test voice twice.
   The second sample must not switch voices or restart after cancellation.
2. Return to Assist, start a session, and ask an English question. Use Describe
   and Read text in the same language. Verify the voice stays consistent and
   note tap-to-first-speech time. An Arabic voice can differ from the English
   voice, but repeated Arabic answers should use the same Arabic selection.
3. While the session stays active, open Settings and test a voice. Automatic
   camera speech must not cut into it. Send a helper message from the dashboard:
   delivery should still be acknowledged; return promptly to Assist to check its
   card and queued speech.
4. Repeat a question and Read text in Arabic. If slow, collect only the numeric
   timing/reason lines above, to distinguish backend work from speech setup.

Installation and passing tests do not establish physical speech quality,
latency or camera success. The previously reported brief whole-screen rotation
distortion is not resolved by this change. No commit, push or merge was made.

## Requested restart and readiness check

At the user's request, restarted the verified backend plus the existing
PostgreSQL and LiveKit containers. The dashboard listener remained running.
No configuration file or real `.env` was edited.

Warmed the restarted image pipeline through its existing authenticated API with
two generated images held in memory, with image storage disabled. Both completed
with detection and OCR status `ok` and no issues: first request **7,276 ms**,
second **1,405 ms** (detector **173 ms**, OCR **809 ms**, embedding **215 ms**).
Ended the temporary session and purged its derived evidence afterward.

Warmed speech recognition with one second of generated silence, with no phone
microphone recording. The expected `422 empty_speech` response arrived in
**3,606 ms**; that temporary session was also ended. LAN backend health returned
`status=ok`, LiveKit HTTP returned `200`, and PostgreSQL reported healthy.
The phone was not connected over USB during these checks; recognition and voice
behavior on the phone still require the user's retest over Wi-Fi.
