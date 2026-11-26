# Samsung working QA checkpoint — 2026-11-26

For the later Base.en English run, see the
[successful English demo checkpoint](english-demo-checkpoint-2026-11-26.md).
The observations below remain the record of this earlier run.

Local checkpoint branch: `backup/working-qa-20261126`.

## Tested startup configuration

The user reports physical Samsung testing with the existing local
`start-viewsense-yoloworld.cmd` launcher and these settings:

```cmd
set "FRAME_RATE_LIMIT_PER_MINUTE=60"
set "VIEWSENSE_DEMO_BILINGUAL_OCR=0"
call "C:\viewsense-models\backend-demo312\start-viewsense-yoloworld.cmd"
```

Run this in Command Prompt using the existing local demo environment. The
launcher is outside the repository and is not included in this checkpoint.
Its reviewed detector settings select `VISION_DETECTOR=yolo_onnx` and the local
`C:\viewsense-models\yolo-world\yolo-world-s.onnx` model. Model weights,
credentials and local environment files must remain outside the commit.
The bilingual OCR opt-in was disabled; this result does not establish Arabic
OCR quality. A 60/min admission limit is not a guarantee of 60 completed
analyses per minute.

## Physical-device results reported by the user

| Scenario | Result |
|---|---|
| Detection | Pass |
| Repeated object questions | Pass |
| Scene changes | Pass |
| Historical questions | Pass |
| Warning beep | Partial |
| Warning speech | Fail |

Warning audio remains unresolved. The existing warning changes and associated
tests are preserved as working source, without claiming that they fix device
playback. No warning-audio root cause was established during checkpoint work.
These observations do not certify navigation safety or general detector/model
accuracy. Other device scenarios and configurations were not verified here.

## Checkpoint scope and verification

This checkpoint preserves the reviewed backend, Flutter mobile and dashboard
source changes, related tests, scripts and project documentation. Existing work
includes current-frame selection/freshness, question grounding, inference
scheduling, speech diagnostics, overlay geometry and warning delivery handling.
No application functionality was changed while preparing this checkpoint.

Staged and unstaged changes were inspected before selecting files. Environment
files (including `.env.example`), generated result reports under `docs/results/`,
temporary backups, caches, logs, recordings, private images and model files are
excluded. Existing documentation references some local result reports that are
intentionally absent from this checkpoint; their historical measurements are
not new verification of this commit. The external launcher and excluded local
configuration are required to reproduce this particular startup setup.

No tests, benchmarks or device sessions were run during checkpoint preparation,
as requested. Earlier test counts in existing documentation were not rerun or
independently confirmed. No dependencies were installed, and no merge or push
was performed.
