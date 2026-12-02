# Who built what: DRAFT for the team to correct

> **DRAFT generated from git history on 2026-11-18. It is not a statement of who did the work.**
> Git only records who committed files. Pair work, review, design, testing on devices, documents
> outside the repo, and AI-assisted commits are not reflected. Each member should correct their
> own row before this goes into the report.

## Method

```bash
git log develop --no-merges --format='@@%an' --name-only
```

Each changed file in each non-merge commit on `develop` (as of `ce1900f`) is counted under one area.
A file changed in 5 commits counts 5 times. Merge commits are excluded. Emails are omitted on purpose.

Areas: `backend/vision+ai` = `app/services/{vision,vlm,grounding}`; `backend/livekit` = LiveKit
services/routes; `backend/core-api` = the rest of `backend/app`; `database` = `app/db` and
migrations; `mobile (legacy Expo)` = `frontend/mobile`.

## Raw counts (file changes per area)

| Git author | Commits | Main areas (file changes) |
|---|---|---|
| Mohamad Farroukh | 11 | backend/tests 93, backend/core-api 77, mobile_flutter 68, docs 48, backend/livekit 33, backend/vision+ai 33, dashboard 27, other 15, scripts 10, database 10, backend/speech 5, mobile (legacy) 2, ci 1 |
| lanansd | 10 | mobile (legacy Expo) 65, mobile_flutter 62, backend/core-api 33, backend/tests 31, backend/livekit 19, dashboard 19, backend/vision+ai 17, docs 14, database 7, backend/speech 6, other 4, ci 2 |
| noura | 20 | mobile_flutter 23, backend/tests 18, docs 9, backend/core-api 3, other 3, backend/vision+ai 2, database 2, dashboard 1, mobile (legacy) 1, scripts 1 |

Commit history on `develop` runs from 2026-11-03 to 2026-11-17.

## Draft responsibility table (to be corrected)

| Member | Suggested primary areas (from counts) | Corrections / additions by the member |
|---|---|---|
| Mohamad Farroukh | Backend API and tests, vision/AI services, LiveKit backend, Flutter app, documentation | |
| lanansd | Mobile app (Expo prototype, then Flutter), backend core and LiveKit, dashboard | |
| noura | Flutter app and CI (Flutter analyze/regression), backend tests, docs | |

## Known gaps in this draft

- Overnight 2026-11-18 branches (`ci/backend-tests`, `feat/benchmarks`, `fix/flutter-livekit-roomoptions`,
  `test/core-hardening`, `feat/bonus-b01-alerts`, `docs/*`) are not merged yet and are not counted.
- Work done in course documents, design, device testing and the presentation is not in git.
- Some large commits bundle several people's work; the committer gets all the credit in these counts.

## Presentation update — 2026-11-19

The presentation must use `[NAME]` placeholders until the team confirms the role table. New project evidence is not assigned to an individual by this git-history draft:

- **VERIFIED:** real phone-to-dashboard video; live YOLO11n detections of laptop, person, and bottle at about one analysed frame per second; CLIP embeddings enabled.
- **NOT VERIFIED:** OCR on the live stream, because it was off in that test.
- **MERGED; PHYSICAL-DEVICE TEST NOT VERIFIED:** box overlays and optional object announcements.
