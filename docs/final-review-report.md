# Lana's final review — actual results, 2026-11-30

Review branch: `fix/final-review-checks`, based on
`feature/final-submission-readiness` at `f3779e49d435f4bc8849bcdccf8064ba33b828ce`.
Changes are uncommitted in the isolated `.review-worktree` directory. The original
checkout was on `develop` with unrelated uncommitted documentation; those files
were left untouched. No commit, push, merge, history rewrite, dependency install,
model download or private `.env` edit was performed. Existing services were not
restarted; they do not yet run these changes.

## 1. Lana's last merge — present; branch-history caveat

After a successful `git fetch origin`:

```text
git merge-base --is-ancestor 63c5b85 HEAD
exit 0
git rev-list --count HEAD..origin/develop
1
git log --oneline HEAD..origin/develop
7d905c6 Merge pull request #48 from nourashalhoub2-del:feature/final-submission-readiness
git diff HEAD origin/develop --stat
(empty)
```

PR #46 is included. The requested missing-commit count is **not zero**: it is one,
because the final candidate has already been merged into develop by PR #48.
Candidate/develop committed trees are identical. No merge was attempted to make
that history count zero. These comparisons concern committed HEAD, before the
uncommitted review fixes.

Feature inspection (changed means modified since `63c5b85`, with the behavior
still present; it does not mean overwritten or missing):

| Feature | Result | Source/wiring |
|---|---|---|
| Door area/height gate and environment settings | Present, changed since PR #46; now enabled in demo | `backend/app/services/alerts/service.py`, `backend/app/config.py`, `backend/app/main.py`, `scripts/start-viewsense-postgres.cmd` |
| Closed-door probability threshold | Present, changed; launcher keeps 1.0 CLIP off switch | Same alert/config/launcher files |
| Bilingual OCR | Present, changed | `backend/app/services/vision/adapters.py` contains `BilingualOcrEngine`; active factory uses `PaddleOcrEngine` with shared detector and secondary Arabic recognizer in `backend/app/services/vision/factory.py` |
| Speech language mismatch | Present, changed | `backend/app/services/speech/providers.py`, `backend/app/api/v1/voice.py`; Flutter `lib/api/voice_question_client.dart` handles the error |
| Warnings do not cut off answers | Present, changed | Flutter `lib/speech/proactive_alert_announcer.dart`: `_playback.isPlaying` / audio-busy guards suppress sound and speech while allowing haptics |
| Read text joins consecutive same-language lines | Present, changed | Flutter `lib/screens/camera_screen.dart`: groups lines and speaks `group.value.join(' ')` |
| Help | Present | Flutter `lib/screens/help_screen.dart`, linked from `lib/navigation/app_shell.dart` |
| History tab | Present | Flutter `lib/screens/history_screen.dart`, included in `lib/navigation/app_shell.dart` |
| Arabic labels | Present | Flutter `assets/labels_ar.json`, loaded by `lib/localization/detector_label_localizer.dart` |
| Google TTS for Arabic | Present, changed | Flutter `lib/speech/answer_playback.dart`: selects `com.google.android.tts` if installed; device voice availability still needs phone testing |

Flutter paths above are relative to `frontend/mobile_flutter/`. None of the
requested features was missing. Static wiring checks are not physical validation.

## 2. Automatic warnings — fixed and regression-tested

Previously, `ALERT_PROXIMITY_ONLY=true` caused `observe` and `observe_door` to
return through `observe_proximity` immediately. It bypassed detector/CLIP door,
wall, sign, new-text, new-object and scene-change alert evaluation.

The stable demo now sets `ALERT_PROXIMITY_ONLY=false`,
`ALERT_DOOR_MIN_AREA=0.25`, `ALERT_DOOR_MIN_HEIGHT=0.7` and
`ALERT_CLOSED_DOOR_MIN_PROBABILITY=1.0`. A detector label specifically saying
`closed door` is required; a plain `door` is not proof that it is closed. The size
gate is area **OR** height, an image-occupancy heuristic rather than a range estimate.

Two small existing-behavior wiring fixes were necessary beyond settings:

- Alert service/ingestion retain fresh proximity cues in full-warning mode,
  including semantically duplicate frames. Fresh duplicate observations also
  evaluate detector/sign/wall warnings while citing the retained frame.
- Flutter's separate repeating door sound now uses the same size gate; otherwise
  a small door could still produce ding-dong even when backend speech was suppressed.

Existing sound/vibration/speech and answer-playback guards remain wired.
Backend wall events require 60% area; Flutter's independent repeating wall tick
starts at 40%. Warning audio is suppressed while an answer/recording is busy;
suppressed events are not queued for later speech. Delivery on a phone remains
**needs physical test**.

Regression tests read actual launcher thresholds, check small/tall/large door
boxes and the duplicate path, verify wall/sign/proximity coexistence, and exercise
proximity preservation in both modes. Focused result: **51 passed**; included in
the full backend run below, not an additional independent total.

## 3. Image enhancement — measured; explicit demo switch added

Command from repository root using the existing model-runtime Python:

```powershell
& 'C:/viewsense-models/backend-demo312/Scripts/python.exe' scripts/final_review_benchmark.py --enhancement-only --out docs/results/final-review-enhancement.json
```

Measured `ImageEnhancer.apply` on generated in-memory RGB arrays: one warm-up,
10 calls per case. No inference, image-quality benefit or physical latency was
measured here. Timing includes the contrast check. Raw [JSON](results/final-review-enhancement.json).

| Input | 640×480 median / p95 | 1280×720 median / p95 |
|---|---:|---:|
| Normal; no enhancement applied | 5.15 / 6.00 ms | 15.68 / 19.21 ms |
| Dark; CLAHE + gamma | 198.46 / 226.07 ms | 637.20 / 702.64 ms |
| Blur flag; unsharp | 63.03 / 66.37 ms | 207.20 / 273.90 ms |
| Dark + blur flags | 254.07 / 260.75 ms | 819.96 / 1046.09 ms |

Set `$env:VIEWSENSE_DEMO_ENHANCEMENT='1'` before starting the launcher; set `0`
and restart to disable. Recommendation: **off for the main latency demonstration;
on for a dedicated Bonus 2 segment**, given up to ~0.82 s median added work at
720p for the combined operation. This does not make unreadable inputs reliable.
The original preview remains unchanged. Existing dashboard `enhancementTag` is
wired to observation provenance and covered by the passing dashboard suite;
observing the tag on an actual phone stream still needs physical testing.

## 4. CPU threads — measured; default 4, configurable

Saved checkpoints used one ONNX thread and one OMP/MKL thread as a conservative
CPU setup. No saved direct 1-vs-4 YOLO measurement justified keeping ONNX at one.
`VISION_THREADS` configures ONNX intra-op threads; it does not set every OCR,
OpenCLIP, Whisper or VLM thread count. The existing heavy-inference gate and all
queue/concurrency/cadence bounds remain unchanged.

Commands, run sequentially with installed local weights:

```powershell
& 'C:/viewsense-models/backend-demo312/Scripts/python.exe' scripts/final_review_benchmark.py --threads 1 --model-root C:/viewsense-models --data-root D:/viewsense-models --out docs/results/final-review-threads-1.json
& 'C:/viewsense-models/backend-demo312/Scripts/python.exe' scripts/final_review_benchmark.py --threads 4 --model-root C:/viewsense-models --data-root D:/viewsense-models --out docs/results/final-review-threads-4.json
```

The validation helper calls existing `benchmarks.speed.run_speed` and
`benchmarks.accuracy.run_accuracy_for` with production provider factories. All
10 measured frames completed detection, bilingual OCR and embeddings successfully,
after five warm-up frames, in each process. OMP/MKL remained 1; effective PyTorch
compute threads after initialization were 1 in both runs.

| Measurement | 1 ONNX thread median / p95 | 4 ONNX threads median / p95 |
|---|---:|---:|
| Full frame, 10 synthetic frames | 964.68 / 1471.18 ms | 803.85 / 1365.09 ms |
| Detection stage | 324.33 / 355.92 ms | 167.06 / 191.89 ms |
| Grounded question service, 20 structured golden questions | 5.26 / 8.95 ms | 4.96 / 7.82 ms |

Four threads reduced median complete-frame time by about 17% in this small run.
The structured-question timings exclude capture, frame processing, STT, TTS,
network and phone playback. In-memory storage was used. This is not a loaded
phone-session benchmark; an existing backend remained running on the machine.
Raw results: [1 thread](results/final-review-threads-1.json),
[4 threads](results/final-review-threads-4.json).

## 5. Launcher portability — fixed; validation passed

Removed the embedded laptop IP and C:/D: executable/model locations from the
stable and experimental launchers. Required shell inputs are
`VIEWSENSE_DEMO_LAN_IP` and `VIEWSENSE_DEMO_MODEL_ROOT`; optional data root/Python
inputs and individual model paths handle split installations. Missing paths fail
with a named variable and exit 2. The experimental launcher delegates to the
portable stable launcher and requires an explicit existing SmolVLM path.

`.env.example` documents all launcher variables while leaving committed streaming
gates false and private values blank. Launcher inputs must be exported by the
calling shell; the cmd file does not parse dotenv. Backend Settings still reads
private `.env`. README now documents IP discovery, model layout, PostgreSQL,
migrations 0001–0009, LiveKit, backend, dashboard, Flutter and enhancement.
Historical sanitized `.cmd.example` files already use supplied roots/URLs and
were left alone. The original checkout's untracked `start-viewsense-local.cmd`
is user work and was not changed.

Check-only execution: default (4 threads), enhancement enabled and 1-thread
override all exited 0. Missing IP, model root, Python and detector path each
exited 2 with the expected message. [Results](results/final-review-launcher.txt).
The valid cases used loopback solely for configuration validation; no server was
started and no LAN connectivity was tested. Required private credentials were
read locally without printing them. A complete startup on another laptop remains
unverified.

## 6. Fresh full automated suites

| Suite | Actual final result | Evidence |
|---|---|---|
| Full backend | **2346 passed, 201 skipped, 0 failed, 0 errors**; 1 deprecation warning; 99.28 s | [Output](results/final-review-backend.txt) |
| Guarded PostgreSQL directory, real local DB | **152 passed, 4 skipped, 0 failed**; 1 warning; 91.11 s | [Output and skip reasons](results/final-review-postgres.txt) |
| Full Flutter tests after tone fix | **240 passed, 0 failed** | [Output](results/final-review-flutter-tests.txt) |
| Flutter analysis after tone fix | **Exit 1: 39 informational findings, 0 warnings/errors** | [Output](results/final-review-flutter-analyze.txt) |
| Dashboard full suite | **141 passed across 21 files** | [Output](results/final-review-dashboard-tests.txt) |
| Dashboard production build | **Passed**, existing >500 kB bundle warning | [Output](results/final-review-dashboard-build.txt) |

Do not add these counts together: backend and PostgreSQL selections overlap,
and opt-in runtimes differ. PostgreSQL's four skips were historical real SmolVLM
and the explicit Phase 8D/8E/8F experimental runs; none is a pass.

From the isolated worktree's `backend` directory:

```powershell
New-Item -ItemType Directory -Force ../tmp | Out-Null
& 'C:/Users/HP/Desktop/multimedia-ai-assistant/backend/.venv/Scripts/python.exe' -m pytest -q --basetemp=../tmp/final-review-backend-verified
& 'C:/Users/HP/Desktop/multimedia-ai-assistant/backend/.venv/Scripts/python.exe' -m pytest tests/test_proactive_alerts.py tests/test_proximity_alerts.py tests/test_image_similarity_ingest.py -q --basetemp=../tmp/final-review-focused-final
```

Use a new basetemp name on subsequent runs. The first unmodified pytest command
hit an inaccessible machine temp directory (207 setup errors); a subsequent
attempt lacked the new temp parent. These were environment/setup errors, not
successful validations. The final full run above supersedes them.

PostgreSQL command, from isolated worktree `backend`, following the documented
existing private test-DB harness (URL never printed):

```powershell
@'
import os, uuid
from dotenv import dotenv_values
from tests.integration.postgresql.pg_safety import compute_fingerprint, assert_pg_integration_allowed
url = dotenv_values('../../.env.phase7b-test').get('TEST_DATABASE_URL')
if not url:
    raise SystemExit('NOT RUN: dedicated local test URL missing')
os.environ['TEST_DATABASE_URL'] = url
os.environ['VIEWSENSE_PG_INTEGRATION'] = '1'
os.environ['VIEWSENSE_TEST_DB_FINGERPRINT'] = compute_fingerprint(url)
os.environ.update(HF_HUB_OFFLINE='1', PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK='True',
    OMP_NUM_THREADS='1', MKL_NUM_THREADS='1',
    VIEWSENSE_REAL_OPENCLIP_CHECKPOINT='C:/viewsense-models/openclip/open_clip_pytorch_model.bin')
assert_pg_integration_allowed(url)
import pytest
raise SystemExit(pytest.main(['tests/integration/postgresql/', '-q', '-ra',
    '--basetemp=../tmp/final-review-pg-' + uuid.uuid4().hex]))
'@ | & 'C:/viewsense-models/backend-demo312/Scripts/python.exe' -
```

The test-only DB name, loopback host and fingerprint were validated before test
table truncation. No development DB tables were truncated. The existing healthy
local PostgreSQL/LiveKit containers were inspected; no pull/reset was performed.

From `frontend/mobile_flutter`: `flutter.bat analyze --no-pub` and
`flutter.bat test --no-pub --reporter expanded`. Existing cached dependencies were
reused without installation. Analysis findings are mostly SDK deprecations plus
an existing brace-style finding; no SDK migration/refactor was attempted.

From `frontend/dashboard`: `npm.cmd test -- --run` and `npm.cmd run build`.
Existing installed dependencies were reused. `git diff --check` also passed.

The saved Phase 9A/9B result was 2324 passed **plus 10 failures** in a different
scope. Candidate commit `f3779e4` subsequently repaired collection and stale
fixtures. No dated full-run artifact supporting the earlier claimed 2343 passes
was found in the saved reports; that figure cannot be reconciled honestly as a
like-for-like result. Use the new exact counts above and their scope.

## 7. Answer mode — documented

Added [answer-mode.md](answer-mode.md) with stable evidence-grounded answers,
optional local SmolVLM switching, saved full/partial/fallback outcomes and a
two-sentence professor explanation. Existing AI models supply evidence even when
the answer layer uses templates. No new SmolVLM generation was attempted and no
physical generation success is claimed.

## 8. Demo checklist — created; phone checks pending

Added [final-demo-checklist.md](final-demo-checklist.md) with EN/AR expected
outcomes and blank ✅/❌ fields for all requested scenarios. **Every phone row
still needs physical testing**, including warning sound/vibration/speech,
far-door silence, no answer interruption, enhancement tag, both languages, QR,
history, consent/blurring and retention. The previous user-reported 20/20 run
does not validate this review's modified settings/code.

## Changed files and remaining work

- Launcher/configuration: `.env.example`, `scripts/start-viewsense-postgres.cmd`,
  `scripts/start-viewsense-generative-demo.cmd`.
- Warning wiring: `backend/app/services/alerts/service.py`,
  `backend/app/services/vision/ingestion.py`,
  `frontend/mobile_flutter/lib/speech/warning_sounds.dart`.
- Regression coverage: `backend/tests/test_proactive_alerts.py`,
  `backend/tests/test_image_similarity_ingest.py`,
  `frontend/mobile_flutter/test/warning_sounds_test.dart`.
- Measurement helper: `scripts/final_review_benchmark.py`.
- Documentation: `README.md`, this report, `docs/answer-mode.md`,
  `docs/final-demo-checklist.md`; fresh outputs under `docs/results/final-review-*`.

Remaining: phone checklist, cross-machine full startup, existing analyzer
informational findings/deprecations and dashboard bundle warning. The literal
zero-missing-commits criterion is unmet because of the existing PR #48 merge
commit, with no committed content difference. Review changes are uncommitted;
they have not been applied to the running services or pushed anywhere.
