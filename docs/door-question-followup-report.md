# Door question follow-up report

Branch: `fix/door-state-and-ui`, continued from `dc4e93d`.
All new phone behavior below **needs physical test** on Samsung SM A515F.
No dependencies were installed and nothing was downloaded.

## Changes by task

- **A — `1dc9f27`**: `backend/app/services/grounding/intent.py` adds all requested
  EN/AR door-state phrases. New `grounding/door_answer.py` answers from the newest
  completed door-bearing capture within 3 seconds, before generic blur refusal or
  generative answering. It retains 0.31-confidence detections, reports the original
  image-relative position and appends the short EN/AR blur caveat. Missing crop
  classification produces the requested uncertainty sentence, never detector-label
  state. `alerts/service.py` exposes the existing crop-state cache (same classifier,
  strict margin and position matching as warnings), including small candidates
  without changing warning size eligibility. `vision/ingestion.py`, `api/deps.py`
  and `questions/question_service.py` connect that cache to questions, retaining
  current-session/scene filters. `vlm/grounded_provider.py` also protects direct
  provider calls with the deterministic uncertainty response. Tests:
  `backend/tests/test_door_questions.py`.
- **B — `6c3cc5b`**: `scripts/start-viewsense-postgres.cmd` supplies provisional
  `VISION_BLUR_MIN_SHARPNESS=0.04` only when undefined by the caller. The dry-run
  and `backend/app/main.py` startup log print only the allowlisted numeric setting.
  Alert-debug startup also enables the existing ingestion sharpness logger.
  `.env.example` and `README.md` document provisional status; the code default
  remains 0.08 and remains overridable. Child-process tests for both default and
  caller override are in `backend/tests/test_physical_warnings.py`.
- **C — `7bac9aa`**: new `backend/app/services/vision/ocr_noise.py` identifies a
  trimmed single numeric, punctuation or symbol character using Unicode categories.
  `api/v1/observations.py` filters these lines from overlay observation responses;
  `alerts/service.py` filters proactive new_text and sign checks. Original evidence
  is retained. The Read text endpoint still returns the original lines;
  `vlm/grounded_provider.py` allows single-character explicit read_text responses.
  Longer lines, single letters and ordinary signs remain available. Tests:
  `backend/tests/test_ocr_noise.py`.
- **D — `a0a032b`**: question-only reuse in `grounding/door_answer.py` retains a
  recent candidate when newer frames have no door box, citing its original timestamp
  and box position. The shared classifier cache requires position overlap (IoU
  at least 0.8); missing/moved/expired cache entries give uncertainty. It emits no
  events and never extends evidence timestamps. Tests in
  `backend/tests/test_recent_door_fallback.py` verify 2.9 s, 3.0 s and 3.01 s,
  absence of additional door warnings, small candidates, session isolation,
  moved boxes and session teardown. The implementation was shared with Task A;
  this commit documents and verifies the detector-gap behavior.

## Sharpness evidence

**No phone DEBUG sharpness statistics were available.** There are no measured
SM A515F min/median/max/sample counts to report. The user confirmed this and
explicitly approved **0.04 as a provisional launcher default**, with physical
validation to follow. The 0.31–0.41 observations are detector confidence scores,
not sharpness measurements. No calibrated unusable-frame boundary is claimed.

Collect the existing `vision_sharpness` lines separately for an ordinary closed
view, an open view with a dark room behind it, and genuinely unusable captures.
Each DEBUG line contains session-local min/median/max and sample count over up to
120 captures. Use a fresh session for each condition so statistics do not mix
conditions. Keep private values and media out of Git. Review measurements before
changing 0.04 or claiming that only unusable frames are flagged.

## Phone retest — needs physical test

1. Use the current installed Flutter build with this backend branch. No Flutter
   source changed. Record the app build, backend commit and selected language.
   Restart the stable launcher from a calling shell with `ALERT_DEBUG=1`; leave
   `VISION_BLUR_MIN_SHARPNESS` undefined for the default test. Verify startup prints
   `blur_min_sharpness=0.04`. In a separate dry-run, set the caller value to 0.025
   and `VIEWSENSE_DEMO_CHECK_ONLY=1`; verify 0.025 is preserved, then return to the
   default test configuration. Do not edit the real `.env`.
2. In EN, run Settings → Test warning and record speech, vibration and red banner.
   Start a fresh camera-consenting session. Present a closed door, wait for a
   completed door detection, and ask every EN phrase listed in the checklist.
   Compare state with the crop result; a supported closed result says “The door
   looks closed.” Below margin it must give the uncertainty sentence. Repeat for
   an open door and compare the corresponding open/uncertain response. Detector
   wording alone must never decide state. Allow the 3 s cache to expire when
   changing states, or start a fresh session.
3. Repeat in AR with every listed Arabic phrase. Verify the exact Arabic prefixes
   in `final-demo-checklist.md`, Arabic speech and image-relative position wording.
   Frame a door separately in the left, centre and right image regions.
4. Reproduce blur flags while a 0.31–0.41 door detection exists. Ask the state
   question while that evidence is within 3 s: expect its state/uncertainty sentence
   and “The image is a bit blurry.” / “الصورة غير واضحة قليلاً.” No blur refusal.
   Compare a dark room behind an open door with an unusable capture, collecting
   numeric sharpness statistics in separate fresh sessions.
5. Observe an open-door candidate, then reproduce detector flicker without changing
   the image region. Ask while its capture is no older than 3 s: recent evidence
   may answer, with the original image position. No additional door warning should
   be created by this fallback. After more than 3 s with no door detection, ask
   again: “I don't see a door right now.” / “لا أرى باباً الآن.” Repeat in a fresh
   session with no door candidate. A run without available crop classification
   must use the uncertainty sentence when a door detection is present.
6. Present single-character decorations such as `4`, `&`, a quotation mark and `:`.
   Confirm no corresponding overlay text label, new_text event or sign event.
   Press Read text and ask explicit read_text questions in EN/AR: the OCR output
   must still include those recognized characters. Compare with a longer line
   such as `Room 4` and ordinary EXIT/Arabic signs, which must remain available.
7. Recheck the existing warning baseline independently: closed-door red banner and
   “Door ahead.” when applicable, open-door information wording without a closure
   claim, and the existing camera-blocked message. Recheck warning delivery, Test
   warning, obstacle-only proximity cues, signs, voice Q&A, counting, Read text EN/AR,
   colour, history, wrong-language message, enhancement switch and scene variants.
   Record actual results in the checklist; do not infer phone outcomes from tests.

## Automated validation

| Command / working directory | Result |
|---|---|
| `backend`: `.venv/Scripts/python.exe -m pytest -q --basetemp=.pytest-door-followup-full-20261130-2` | 2535 passed, 201 skipped, 0 failed; one Starlette/AnyIO deprecation warning; 119.23 s |
| `frontend/mobile_flutter`: `flutter analyze --no-pub` | 0 errors, 0 warnings, 38 infos; exit 1 because infos are fatal by default; 78.8 s |
| `frontend/mobile_flutter`: `flutter test --no-pub --reporter expanded` | 274 passed, 0 failed; 38 s |
| `frontend/dashboard`: `npm test -- --run` | 141 passed in 21 files, 0 failed; 2.88 s |
| `git diff --check` | Passed |

The 38 Flutter infos match the previous baseline: 37 installed-SDK deprecation
notices and one existing missing-braces notice in `camera_screen_test.dart`.
No Flutter source changes were needed. Opt-in backend skips do not establish
physical/model behavior. The first backend run found two old expectations
contradicting the requested behavior: explicit reads excluded single letters, and
an absent door question expected the generic pending-analysis response. Follow-up
commits `ea639d6` (Task C) and `520727a` (Task A) retain the low-confidence and
scene-isolation checks while adopting the requested outputs. Those two files
passed all 33 tests before the full rerun.

The real `.env` and `.review-worktree/` were not edited or staged. Only source,
configuration examples, launcher, tests and docs were committed. No push, merge,
history rewrite, private media, model weights or credentials were involved.
