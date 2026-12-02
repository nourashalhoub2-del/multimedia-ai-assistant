# Door evidence, transcript, crop votes and OCR follow-up

Branch: `fix/door-state-and-ui`, after the merged UI redesign. No phone success
is claimed. **0.03 is a provisional, configurable margin default**, approved by
the user for synthetic-only validation. No phone margin samples were available.

## Changes and commits

- Task 1 — `2d6c969`, additional regressions `f1a6a58`: retain five seconds of
  analysed metadata independently of the eight RGB preview slots. Early detector
  results and near-duplicate captures survive RGB eviction, store refreshes and
  the question context's 20-frame cap. Choose the newest qualifying door capture
  using `VISION_DETECTOR_CLASS_MIN_CONFIDENCE` with the global detector threshold
  as fallback. A newer empty frame does not erase it. Session, consent and scene
  checks remain in place. Question reuse emits no warning and preserves the
  original capture timestamp. The existing crop-vote lifetime remains three
  seconds: evidence aged three to five seconds can establish presence while
  returning uncertainty about state.
- Task 2 — `ed3fb9d`: door plus any requested state keyword matches regardless
  of leading words or conjunction. Includes the three reported Whisper strings,
  Arabic variants and Arabic diacritics. Existing intent precedence is retained.
- Task 3 — `9282df7`: use the six requested prompts and provisional 0.03 default.
  A second vote inspects a 24-by-24 grid of the crop and a region extending 25%
  of its width on each side. A connected contrasting region covering at least
  20% and spanning at least 11 rows votes open. At least 85% of the crop in its
  dominant RGB bin votes closed. Otherwise the cue abstains. Both votes must
  agree; disagreement or either abstention returns uncertainty. These heuristic
  constants are synthetic regression choices, not measured phone calibration.
- Task 4 — `56dab4b`: trimmed, normalized pure-digit lines of one or two characters
  in any script are filtered from overlay, new_text and sign checks. Explicit
  Read text retains them. Existing single-symbol filtering remains.

## Changed files

- Evidence: `backend/app/api/deps.py`,
  `backend/app/services/grounding/door_answer.py`,
  `backend/app/services/questions/question_service.py`,
  `backend/app/services/vision/ingestion.py`,
  `backend/app/services/vlm/frame_image_cache.py`.
- Intent: `backend/app/services/grounding/intent.py`.
- State: `.env.example`, `backend/app/config.py`,
  `backend/app/services/alerts/door.py`,
  `backend/app/services/alerts/service.py`,
  `scripts/start-viewsense-postgres.cmd`, `docs/door-state-calibration.md`.
- OCR: `backend/app/services/vision/ocr_noise.py`.
- Tests: `backend/tests/fixtures/door_crops.py`,
  `backend/tests/test_door_questions.py`, `backend/tests/test_door_state_ui.py`,
  `backend/tests/test_door_visual_votes.py`, `backend/tests/test_ocr_noise.py`,
  `backend/tests/test_recent_door_fallback.py`, `backend/tests/test_warning_retest.py`.
- This report: `docs/door-physical-followup-2026-11-30.md`.

No Flutter or dashboard source changed. No dependency was installed or downloaded.
The real `.env` and excluded worktrees were not edited or staged. No media, model
weights or credentials were committed. No push, merge or history rewrite occurred.

## Synthetic margin measurements

`test_door_visual_votes.py` uses a controlled embedding double, generated white
door geometry and dark/plain or textured openings. These are measured scorer
outputs with known fake vectors, **not real OpenCLIP accuracy measurements**.

| Fixture | Signed CLIP margin | Visual vote | Contrast fraction | Result |
|---|---:|---:|---:|---|
| Uniform closed | +0.040000 | +1 | 0.000000 | closed |
| Dark opening | -0.040000 | -1 | 0.416667 | open |
| Textured opening | -0.040000 | -1 | 0.416667 | open |
| Closed CLIP / opening pixels | +0.040000 | -1 | 0.416667 | unsure |
| Open CLIP / uniform pixels | -0.040000 | +1 | 0.000000 | unsure |
| Low-margin uniform | +0.020000 | +1 | 0.000000 | unsure |
| Adjacent opening | -0.040000 | -1 | 0.208333 | open |

At an explicitly configured 0.08 threshold, +0.04 remains uncertain. This verifies
the intended difference at provisional 0.03 without claiming calibration.

The stable launcher enables the door logger with `ALERT_DEBUG=1`. Its line is:

```text
door_votes <closed_similarity> <open_similarity> <signed_margin> <CLIP_vote> <visual_vote> <contrast_fraction>
```

Everything after `door_votes` is numeric. Votes: +1 closed, -1 open, 0 abstain.
No pixels, text or identifiers are included. Cache hits can reuse a vote for
three seconds, so a DEBUG line is not expected for every frame.

## Validation

| Directory / command | Result |
|---|---|
| `backend`: `.venv/Scripts/python.exe -m pytest -q --basetemp=.pytest-door-all-20261130-c` | 2,584 passed, 201 skipped, 0 failed; 179.86 s; one existing Starlette/AnyIO deprecation warning |
| `backend`: `.venv/Scripts/python.exe -m pytest -q tests/test_recent_door_fallback.py --basetemp=.pytest-door-reused-20261130-b --tb=short` | 35 passed, 0 failed; final strengthened early-stage/reused-ID coverage |
| `frontend/mobile_flutter`: `flutter analyze --no-pub` | 0 errors, 0 warnings, 40 infos, all installed-SDK deprecation notices in untouched Flutter files; exit 1 because infos are fatal by default |
| `frontend/mobile_flutter`: `flutter test --no-pub --reporter expanded` | 302 passed, 0 failed |
| `frontend/dashboard`: `npm test -- --run` | 141 passed in 21 files, 0 failed |
| `git diff --check` | Passed |

The full backend run collected tests before the final reused-ID parameter was
added. After that test-only addition, the complete affected file passed all 35
cases; backend implementation did not change. Earlier focused checks passed:
86 door-evidence cases, 172 intent/related-question cases, 161 combined crop and
door regressions, 7 independent visual-vote cases, and 32 Unicode OCR cases.
These focused counts overlap and must not be added to the full-suite count.
An initial added fixture attempted to copy a missing embedding provenance;
correcting that test setup produced the final 35 passing cases.
Opt-in backend skips and synthetic fixtures do not establish phone behavior.

## Exact SM A515F retest steps — needs physical test

1. Keep the currently installed new-UI Flutter build. Record its build and the
   backend commit. In the same PowerShell session that already supplies the
   stable launcher's local model/LAN settings, run:

   ```powershell
   $env:ALERT_DEBUG = '1'
   $env:ALERT_DOOR_STATE_MIN_MARGIN = '0.03'
   $env:VISION_BLUR_MIN_SHARPNESS = '0.04'
   .\scripts\start-viewsense-postgres.cmd
   ```

   Do not edit the real `.env`. The explicit shell values ensure an old local
   override does not prevent this provisional test. Verify startup sharpness
   0.04 and the effective detector class thresholds. Start a fresh consenting
   camera session on the phone; select EN.
2. Frame the closed white door straight on. When the overlay shows door 0.41 or
   0.38, ask `Is the door closed or open?`. Repeat while the newest completed
   frame flickers without a box, keeping the same view and asking within five
   seconds of the door detection. Expect a door state or uncertainty answer,
   with image-relative position and the blur caveat when flagged. It must not
   give the absent-door sentence while qualifying current-scene evidence remains.
   Collect numeric `door_votes` lines for this closed condition.
3. Use a new session or wait more than five seconds before presenting an open
   door with a visible dark opening. Repeat the question and collect the numeric
   votes. Agreement above the margin produces open/closed; disagreement,
   low margin or missing/expired crop assessment produces uncertainty. Repeat
   with different ordinary lighting and a partly visible opening. Record the
   observed state and both votes; uncertainty remains an acceptable outcome.
4. Say each reported transcript variant, or enter it through the existing text
   question flow to isolate routing from speech recognition:
   `It's the door closed or open.`, `with the door closed or open.`, and
   `is the door closed on open.`. Repeat with `door locked` and
   `was that door opened and closed`. In AR repeat `هل الباب مغلق`,
   `هيدا باب مسكر ولا مفتوح`, `باب مقفل`, and `مع الباب مفتوح`.
   Every phrase must reach the door response instead of unknown intent.
5. Keep the camera/session running without any qualifying door detection for
   more than five seconds. Ask again: expect `I don't see a door right now.` /
   `لا أرى باباً الآن.`. Repeat in a fresh session that has never seen a door.
   Check that question-only reuse has not emitted an extra door warning.
6. Present `٢٢` and `22`, then another script's two-digit line. When OCR recognizes
   them, verify no corresponding overlay OCR label, new_text or sign event.
   Press Read text and ask `read text` / `اقرأ النص`: the recognized digits must
   remain available. Compare `Room 22`, `EXIT`, `خروج` and three-digit lines,
   which must remain available to normal presentation/events.
7. Recheck `What is in front of me?`, laptop counting, EN/AR Read text, Test warning,
   voice Q&A, history and new-UI controls. Record actual phone results and separate
   closed/open numeric margin samples before revisiting the provisional threshold.
