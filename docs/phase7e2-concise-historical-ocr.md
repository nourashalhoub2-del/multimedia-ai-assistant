# Phase 7E.2 — concise historical OCR answers

Branch: `feature/historical-text-retrieval`; included in the complete Phase 7E
checkpoint with Phase 7E and Phase 7E.1. No merge or push.

## Changes

`historical_text_wording.py` supplies deterministic, short English/Arabic
wording independently of structured evidence. General answers speak up to three
distinct complete readings within a small character budget, with relative time.
Mixed capture ages are described as the **latest reading**, not all assigned one
timestamp. Long readings remain whole in citations and receive a short pointer
rather than a truncated word/number. Specific-word answers confirm briefly or
remain uncertain. No-match wording does not assert that a word was never seen.

Speech deduplication uses case/whitespace-normalized keys; every selected capture
still retains its original evidence ID, timestamp and complete OCR snippet under
the existing retrieval/evidence limits. Duplicate observations never increase
confidence or remove an uncertainty condition. Source OCR, provenance, confidence,
quality flags, session-store persistence and dashboard evidence are unchanged.
The same concise answer text flows through the existing voice/TTS path.

Room-number routing now covers `room no`, past-tense room questions, Arabic
`نمرة الغرفة` and related variants while retaining object-count routing.
Exact labeled identifiers are prioritized over unrelated OCR fragments, including
joined `ROOM205`. Extraction never joins separated digits or repairs `2O5`/`20?`.
Ambiguous, incomplete and conflicting room readings remain uncertain. Full source
lines remain in citations, even when speech includes only their room identifier.

## Absent-word investigation

Found a deterministic routing gap for past-tense specific-word questions without
an explicit `before`/`earlier`, e.g. `Did you see the word BANANA?` and Arabic
equivalents. These now route to historical literal lookup. Exact stored-word
boundaries, literal SQL escaping and uncertainty for no retained match remain.

The voice orchestrator passes the original STT transcript into `QuestionCreate`
and returns both transcript and answer question text. Controlled STT tests prove:
an absent BANANA is uncertain, retained EXIT is confirmed, and an altered EGGSIT
transcript remains EGGSIT and is uncertain. There is no silent transcript repair.
The original failed physical question/transcript has not been supplied, so its
cause cannot yet be attributed to Whisper versus routing/retrieval. Compare the
returned transcript with the intended literal word before drawing that conclusion.
No microphone recording, transcript log, Whisper setting or model was changed.

## Validation

- **478 passed**: bilingual wording, deduplication, full citations, weak repeated
  OCR, room extraction/routing, missing digits, relative ages, expiration,
  session scope, object-history confidence and unchanged controlled voice flow.
- **45 passed** against safeguarded disposable localhost `viewsense_test`:
  OCR persistence/retrieval, spoken deduplication with all capture refs retained,
  exact 180-second expiry, session isolation/consent, existing object history and
  retention regressions. No production database cleanup or test data was used.
- One existing Starlette/AnyIO deprecation warning. `git diff --check` passed.

Latest physical validation, as reported by the user: **8 passed, 2 partial,
zero failures, 1 untested**. This supersedes the earlier physical totals.
Arabic general historical retrieval passed previously but was **not retested**
in the latest physical validation; do not count it as a fresh pass.

Remaining physical limitations are absent-word handling and Arabic room-number
retrieval. Their end-to-end reliability is not fully validated by the automated
passes. An absent-word lookup must remain uncertain when no retained literal
match exists; this does not prove the word was never seen. The original failed
question/transcript remains unavailable, so the cause cannot be assigned to STT
or retrieval. Arabic room identifiers remain subject to OCR, transcription and
routing limitations; incomplete or ambiguous digits must not be repaired or
confirmed. Existing OCR reliability limits and bounded retrieval remain; unclear
source OCR cannot be reconstructed by shorter wording.

## Complete checkpoint — 2026-11-29

Preserves bilingual historical OCR retrieval, explicit Read Text persistence,
original-capture OCR evidence integrity, specific-word and room-number routing,
concise bilingual spoken answers, deduplication, uncertainty and evidence
citations. Retention remains strictly under 180 seconds with session isolation.
The latest automated results are **478 focused regressions passed** and
**45 PostgreSQL tests passed**, as recorded above; tests were not rerun while
saving this checkpoint. The checkpoint adds no functionality, tests,
optimization or dependencies. Only relevant source, existing tests and Phase 7E
documentation are included; credentials, models, private media, logs, `.env`,
`tmp/` and unrelated reports are excluded.

## Restart

Stop the backend with Ctrl+C in its owning terminal, then:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker start viewsense-postgres-dev
& '.\scripts\start-viewsense-postgres.cmd'
```

No database migration or frontend rebuild. No changes to Whisper, models,
streaming, retention, confidence thresholds or dependencies; no downloads,
paid APIs or pushes.
