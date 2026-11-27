# Multilingual demo Phase 2 — 2026-11-26

Branch: `feature/multilingual-demo`; protected English checkpoint: `6ef5c65`.

## Physical Tiny results reported before this change

English detection, object Q&A, OCR button, warning beep and spoken warning passed.
Counting was partial, voice OCR needed retries, and a historical question failed.
Arabic transcription was inaccurate, especially Lebanese dialect. Correctly
transcribed Arabic questions received English answers. Arabic automatic spoken
warnings worked. These observations do not validate this new implementation.

## Language trace and root causes

1. Flutter's selected locale supplies voice `language` (STT). CameraScreen chooses
   `answer_language` separately using AnswerLanguageGuard and `/capabilities`.
   The separate multilingual launcher did not enable the existing draft Arabic
   answer flag, so capabilities advertised English only and Flutter correctly
   requested English answers. This was independent of transcription quality.
2. The voice API checks the answer-language policy, then passes validated STT
   output into QuestionService with `answer_language`. Typed `/questions` requests
   carry the answer language directly. No implicit translation or language guess
   is added to either route.
3. Intent matching uses a separate NFKC/harakat/tatweel-normalized string. Lebanese
   scene/presence/count/history/read cues and laptop/cup aliases were missing.
   Accusative forms such as `كوبًا` and `حاسوبًا` were not recognized as targets.
4. GroundedTemplateProvider already localized detector names, image positions,
   counts, OCR wrappers and uncertainty. Missing routing bypassed those paths.
   Its stricter historical yes/no handling was English-only; Arabic now uses the
   same evidence checks with Arabic wording, including bounded non-detection and
   missing/weak-history uncertainty. Freshness thresholds are unchanged.
5. The STT adapter's returned transcription is preserved verbatim in the voice
   response, question and stored Q&A; matching normalization never overwrites it.
   `/history` returns that stored question, answer, language and citations.
6. VoiceQuestionController plays backend audio or passes the answer language to
   device TTS. Existing Arabic installed-locale selection (`ar-SA` in tests),
   Google/default-engine fallback and English engine restoration remain unchanged.
   Arabic transport errors and unknown recorder errors now show localized text
   instead of English enum names. The existing Arabic-disabled API error is also
   localized; machine-readable error codes remain unchanged.

## Configuration and scope

Only the separate external launcher
`C:\viewsense-models\backend-demo312\start-viewsense-multilingual.cmd` now sets
`ARABIC_ANSWER_DRAFT_ENABLED=true`. `.env.example` documents the existing flag
with default false. Arabic remains draft, not certified. Grounded answers use
actual selected detections/OCR/history; aliases do not create detections or counts.
OCR remains English-only (`VISION_OCR_LANGUAGE=en`, empty secondary recognizer,
`VIEWSENSE_DEMO_BILINGUAL_OCR=0`). Models, warning playback, inference scheduling,
video settings and freshness/retention limits were not modified.

Both English launchers retain SHA-256
`3bdbbef49e881cbe590d36660262a859ec5d10d7b92cab49635689d7a0e7ea6e`.
No dependencies, downloads, commit, push or merge.

## Focused checks

- Core English/Arabic routing, policy, question-specific grounding, speech and
  voice HTTP regressions: **239 passed**. New cases exercise all twelve supplied
  phrases through typed and voice routes, raw-text/history preservation, evidence
  citations, localized uncertainty/errors, draft capabilities and English OCR.
  Additional cases check split-position counts, absent objects, weak history,
  full-session retrieval beyond recent frames and other-session isolation.
- Existing grounding, proactive alerts and OCR-freshness checks: **137 passed**.
- SmolVLM grounding checks: **47 passed, 1 failed**. The existing timeout test
  expects 12 seconds while unchanged production code caps reasoning at 6 seconds.
  The same failure was reproduced from a pristine export of branch HEAD; neither
  the runtime policy nor that unrelated test was changed.
- Flutter language/voice/error/TTS tests: **27 passed**; existing warning and
  history UI tests: **30 passed**. All used `flutter test --no-pub`.
- Backend suites used the existing Python 3.12 environment with pytest cache
  disabled and temporary outputs under `tmp/`. Existing Starlette/AnyIO
  deprecation warning remains. `git diff --check` passed.

These are structured-evidence tests with fake STT/TTS, plus Flutter method-channel
checks. They do not improve or measure Tiny recognition, prove audible phone
pronunciation, or establish Arabic OCR support. Native-speaker review and another
physical Samsung English/Arabic pass remain necessary. An incorrectly recognized
question can still route incorrectly; raw transcription stays visible for review.

## Restart and physical check

Stop the running backend with Ctrl+C. Keep the existing LiveKit service running.
From PowerShell:

```powershell
$env:VIEWSENSE_DEMO_MILD_BLUR = '0'
$env:VIEWSENSE_DEMO_ROTATION_RETRY = '0'
& 'C:\viewsense-models\backend-demo312\start-viewsense-multilingual.cmd'
```

In another terminal, from the repository root, rebuild/relaunch the changed
Flutter UI using the current laptop LAN address and device identifier:

```powershell
Set-Location frontend/mobile_flutter
flutter run --no-pub -d <device> --dart-define=VIEWSENSE_API_BASE_URL=http://<LAN-IP>:8000/api/v1/
```

Create a new phone session to refresh capabilities. Select Arabic in Settings.
Capabilities should advertise Arabic answers as draft and OCR as English only.
Test the twelve requested phrases, inspect the transcript first, then verify
Arabic answer text and audible Arabic output. Repeat English detection, Q&A,
counts, OCR button/voice, history and warnings. Preserve English-only OCR even
when the UI/STT language is Arabic. No live backend or device session was started
while preparing this change.
