# Phase 6B checkpoint — targeted question interpretation

Branch: `feature/qa-intent-fix`. Protected previous checkpoint: `c1473ed`.
This checkpoint saves the completed Phase 6B source and tests plus the physical
Samsung results reported on 2026-11-28. Saving it makes no further functional
or performance changes.

## Physical Samsung results

User-reported total: **9 passed, 3 partial, 1 failed**. The individual mapping
of all 13 checks was not supplied; no additional outcomes are inferred.

Confirmed working in this run:

- English counting when transcription is correct.
- Targeted English historical questions using both “earlier” and “before”.
- Arabic scene description and the OCR read button.
- Continuous detection, warning beep and spoken warnings.

Remaining limitations:

- Whisper Tiny transcription errors.
- Inconsistent Arabic counting and targeted historical answers.
- Inconsistent Arabic voice OCR.

Correctly transcribed `اقرأ النص` and a diacritized variant passed backend
routing/API tests. No failed Samsung transcript was available during the
implementation investigation, so the physical Arabic voice OCR failure has
not been attributed conclusively to transcription or routing. Passing
simulated voice tests does not establish real microphone/STT accuracy.

## Saved implementation

- `backend/app/services/grounding/intent.py`: count-command variants and Arabic
  historical phrasing; matching normalization remains separate from raw text.
- `backend/app/services/questions/retrieval_router.py`: named-object history
  uses label-filtered retrieval without image-similarity retrieval; current
  sightings cannot fill the bounded page ahead of older matching evidence.
- `backend/app/services/vlm/grounded_provider.py`: explicit numeric counts,
  uncertainty for unknown count targets, and target-specific historical answers.
- `backend/tests/test_qa_intent_fix.py`: correctly transcribed English/Arabic
  HTTP questions independently of STT; simulated voice OCR, raw-text preservation,
  current-only counts, historical retrieval and uncertainty regressions.
- `backend/tests/test_question_retrieval_router.py` and
  `backend/tests/test_question_routing_cases.py`: targeted history expectations.

Evidence grounding, uncertainty and freshness safeguards remain in place;
current detections do not establish historical sightings. Whisper Tiny, the
stable bilingual launcher, OCR providers, inference scheduling, warnings and
the Flutter application are unchanged. No models, recordings, private images,
credentials, logs or temporary artifacts belong to this checkpoint.

## Validation recorded during implementation

The final focused run reported **352 passed, 1 failed** across:
`test_qa_intent_fix`, `test_arabic_demo_routing`, `test_question_specific_answers`,
`test_question_routing_cases`, `test_question_retrieval_router`, `test_grounding`,
`test_live_ocr_freshness`, `test_current_view_selection`, `test_speech_pipeline`,
`test_stt_language_rejection_evidence`, `test_smol_vlm_provider` and
`test_questions_api` (all under `backend/tests`, with `.py` suffixes).

The failure was
`test_post_question_unsupported_language_mock_returns_422[ar-not certified]`:
an existing assertion expects an English phrase but receives the localized
Arabic rejection. It was reproduced independently at `c1473ed`; it remains
unchanged. An existing Starlette/AnyIO deprecation warning was also emitted.
These are prior implementation results, not a new test run while saving.

Both external bilingual launcher SHA-256 hashes were verified unchanged during
implementation: `F0185CDEB6659DAEB04A5139DC404E09F5C94BA64C62186715E21E232F5CE0BF`.

## Restart

Stop the existing backend with Ctrl+C in its owning terminal; keep LiveKit
running. From PowerShell:

```powershell
$env:VIEWSENSE_DEMO_BILINGUAL_OCR = '1'
& 'C:\viewsense-models\backend-demo312\start-viewsense-stable-bilingual.cmd'
```

Create a new Samsung session. In-memory history is lost on backend restart.
No service restart, dependency installation, merge or push is part of saving
this checkpoint.
