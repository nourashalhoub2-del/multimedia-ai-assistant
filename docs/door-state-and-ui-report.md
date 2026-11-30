# Door state and Assist UI follow-up

All implementation commits are on `fix/door-state-and-ui`. The earlier branch
was not modified. The user-reported working phone warning delivery and Test warning
are baseline evidence; every new behavior below remains **needs physical test**.

## Per-task changes

1. **Launcher thresholds** — `scripts/start-viewsense-postgres.cmd` supplies
   `door:0.2,closed door:0.2,open door:0.25` only when the calling shell has not set
   `VISION_DETECTOR_CLASS_MIN_CONFIDENCE`. The existing launcher alert threshold
   0.2 is retained. `backend/app/main.py` and the dry-run print the allowlisted
   effective class thresholds. `.env.example` and `README.md` document the defaults.
   An actual child-process regression checks both default and caller override.
2. **Area-only door gate** — `backend/app/config.py`,
   `backend/app/services/alerts/service.py`, launcher and the existing phone tone
   helper use area, never height, for warnings. Default area is 0.35; information
   starts at 0.08. The legacy height setting remains parseable but is ignored.
   Area 0.15 / height 0.8 is information; area 0.40 is a warning for unknown/closed.
   Separate information/warning cooldown keys are retained.
3. **Crop state without photos** — `backend/app/services/alerts/door.py` averages
   three closed and three open prompt scores from existing local OpenCLIP. The
   strict margin is configurable, default 0.08. Detector wording never influences
   state, even on missing pixels, missing provider or inference failure. There is
   no SmolVLM dependency. Every eligible door crop is considered; the most relevant
   warning candidate wins the per-frame event. Bounded per-session caches reuse
   box positions with IoU ≥0.8 for up to 3 s and retain no pixels. The existing
   heavy-inference gate/executor bounds crop calls. State/cooldown caches clear on
   session teardown. EN/AR wording is closed/open/generic; qualified closure wording
   is removed. `frontend/mobile_flutter/lib/localization/alert_message_localizer.dart`
   shares that wording between speech and banner. `door_calibration.py` adds the
   optional external prototype-average hook; it is unset and reads no photos here.
4. **Obstacle-only generic cues** — the alert service intersects configured classes
   with supported physical obstacle labels from the 114-class vocabulary.
   Launcher, settings and example defaults remove electronics and small objects.
   Large laptop does not warn; a large confident chair does. The detector boxes and
   question-answer evidence still include these ordinary objects. A vocabulary test
   checks every permitted label exists in `scripts/yolo_world_vocabulary.txt`.
5. **Visible phone warnings** — `widgets/proactive_alert_banner.dart` uses dark red
   (`#B71C1C`) with large white text/icon for warning severity, and neutral styling
   for information. Known alert text is localized EN/AR. `screens/camera_screen.dart`
   places the banner above scrollable content, allocating layout space instead of
   covering Ask/Stop/Read text. A 3 s timer expires/replaces it; information cannot
   displace an active warning. Existing TalkBack liveRegion behavior is retained.
   Widget tests check EN/AR color/wording/RTL and timer/control non-overlap.
6. **Recent usable frame and blur fallback** — `schemas/evidence.py`,
   `schemas/vlm.py` carry a numeric sharpness signal from the pipeline into selection.
   `services/grounding/evidence.py` prefers the sharpest usable completed capture
   in the last 2 s; blurry empty frames do not mask a recent detection-bearing
   capture. Capture timestamps/scene filters remain in force. Legacy frames without
   sharpness retain prior ordering; explicit OCR reads and historical retrieval keep
   their existing evidence selection paths. `questions/question_service.py` routes
   blurry detection-bearing visual questions through grounded evidence instead of
   an unnecessary generative refusal. The grounded provider adds the requested
   short EN/AR caveat; all recent blurry empty captures still produce a blur refusal.
   `vision/decoder.py` and `vision/factory.py` expose `VISION_BLUR_MIN_SHARPNESS`
   with its original 0.08 default. Ingestion logs DEBUG min/median/max over a bounded
   recent 120-capture numeric series separately per session, once per capture.
7. **Scene variants** — `services/grounding/intent.py` accepts “in the front” as
   well as “in front”; the short grounded route accepts it too. All eleven requested
   EN/AR variants are tested for scene routing and absence of the unknown-intent
   reason, using actual evidence-based answers.

Backend paths above are under `backend/app/`. Flutter paths are under
`frontend/mobile_flutter/lib/`. New regression files are
`backend/tests/test_door_state_ui.py`, `test_recent_sharpness.py`,
`test_scene_phrases.py`. Existing alert, crop-fixture, grounding-quality, tone,
camera and proactive-alert tests were updated for the requested behavior.

## Calibration evaluation

| Metric | Real-photo result |
|---|---|
| Photos accessed/evaluated | **0** |
| Closed leave-one-out accuracy | **N/A — not evaluated** |
| Open leave-one-out accuracy | **N/A — not evaluated** |
| Combined leave-one-out accuracy / unknown rate | **N/A — not evaluated** |

The task explicitly requests the no-photo path. The stated external photo location
was not inspected or read. Synthetic fixtures verify logic, margin/fallback and crop
boundaries; they are not calibration accuracy. The optional hook and ten-photo
procedure are in `docs/door-state-calibration.md`. It remains unset.

## Exact phone retest steps — needs physical test

1. Install the new Flutter build on SM A515F and SM A325F. Record device, build,
   branch/commit and language. Run Settings → Test warning in EN and AR and record
   the three output channels independently before testing automatic events.
2. Restart the stable launcher with `VIEWSENSE_DEMO_ALERT_DEBUG=1`, enhancement off,
   and calibration unset. Check effective class thresholds, door confidence 0.2,
   area 0.35; retain the configured state margin 0.08. Test a caller override using a separate launcher
   dry-run; verify it is preserved rather than silently replaced.
3. Start a fresh consenting session. Use stationary door views for the tiny,
   medium and large box cases. In particular, area 0.15 / height 0.8 must produce
   information only; area 0.40 with unknown/closed state must warn. Record frame
   geometry and state rather than relying on detector state wording.
4. Compare clearly open and closed examples in both languages. A false detector
   state label must not determine the spoken state. Below the strict margin,
   expect only the generic door wording. Use fresh sessions or wait for the cache
   and cooldown when switching examples. Close open state is information; close
   unknown/closed state gets tone, vibration and red banner. Check cooldown, then
   end/start the session to test cache reset.
5. Show a large laptop, then a large chair. Laptop remains available to boxes/Q&A
   without a generic obstacle warning; the qualifying chair warns.
6. Verify the red localized banner is at the top for about 3 s. Check RTL,
   TalkBack liveRegion and that it does not overlap Ask/Stop/Read text, including
   larger system text and landscape. Verify information uses the neutral style.
7. Reproduce ordinary blur flags while detections remain present. Ask a scene
   question: expect supported objects plus the short blur caveat. Compare a newer
   poor frame with a sharper usable capture inside 2 s. An all-blurry empty recent
   view should still abstain. Review numeric sharpness DEBUG statistics.
8. Test every requested scene phrase in EN/AR, including “what is in the front of
   me”, “describe what you'll see” and “شو قدامي”; no unknown-intent prefix.
9. Recheck voice Q&A, counting, Read text EN/AR, colour, history, wrong-language
   message and enhancement switch. Recheck EXIT/Arabic sign alerts, busy-answer
   overlap and the large-object → poor-empty-capture warning. Keep logs/media out
   of Git and record actual results in `docs/final-demo-checklist.md`.

No phone behavior, real-photo classifier accuracy or improvement to the separate
generative launcher's model quality is claimed by these code/test changes.

## Final validation

| Command / working directory | Result |
|---|---|
| `backend`: `.venv/Scripts/python.exe -m pytest -q --basetemp=.pytest-door-ui-full-20261130-2` | **2447 passed, 201 skipped**, one Starlette/AnyIO dependency deprecation warning; 112.73 s |
| `frontend/mobile_flutter`: `flutter test --no-pub --reporter expanded` | **274 passed**, 0 failed; 23 s |
| `frontend/mobile_flutter`: `flutter analyze --no-pub` | **0 errors, 0 warnings, 38 infos**; exit 1 because informational diagnostics are fatal by default |
| `frontend/dashboard`: `npm test -- --run` | **141 passed in 21 files**, 0 failed |
| `git diff --check` | Passed |

The 38 remaining Flutter notices are the existing installed-SDK Material/localization
deprecations (37) and the pre-existing missing-braces notice in an image-storage
camera test. No dependency installation/download was performed. The real `.env`
and `.review-worktree/` were not modified or staged. No push/merge/history rewrite
was performed.

The first full backend run found one old factory test that asserted the exact
keyword dictionary of a decoder partial. `test_vision_robustness.py` now tests
actual blur behavior for default and configured thresholds. Its 14 tests passed;
the subsequent full run above passed. Skipped opt-in tests and synthetic fixtures
do not establish new phone behavior.

Implementation commits: `092a7e4` launcher, `faa1c86` area gate, `c0d85b2` crop state,
`ff212b4` obstacles, `d937db9` warning banner, `3f950b8` recent sharpness/blur fallback,
`f79ef26` scene variants. `bdb5e21` records the factory behavior regression follow-up;
the checklist/report and explanatory comments are in a final documentation commit.
