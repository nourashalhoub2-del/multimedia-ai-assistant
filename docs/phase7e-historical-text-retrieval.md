# Phase 7E — historical OCR text retrieval

Branch: `feature/historical-text-retrieval`. Base: `a94161a` (stable privacy
image storage `47aa95e` plus validated dashboard QR pairing). No experimental
native or backend live anonymization is included.

## Behavior and implementation

`grounding/intent.py` distinguishes historical text questions from current OCR
and object history. Supported examples include English text/word/room-number
questions and `ماذا قرأت من قبل؟` / `هل رأيت كلمة خروج من قبل؟`.
Safety questions retain precedence. The existing Arabic answer-language gate
still applies; the validated launcher enables grounded Arabic drafts.

`questions/historical_text.py` uses the existing session-scoped visual-memory
query over persisted OCR. Literal words/phrases are extracted from quotes or
word/phrase cues; SQL LIKE wildcard characters are escaped by the existing
parameterized query. Word boundaries are checked before answering, so EXITED
does not establish EXIT. There is no fuzzy completion or translation of a lookup.
General history uses the additive `ObservationQuery.has_text` filter in both
memory and PostgreSQL, avoiding displacement by recent frames without OCR.
No migration, OCR/model change or new dependency is required.

Historical OCR answers bypass current-frame waiting, refresh, scene filtering,
semantic retrieval and VLM generation. They work with the current camera covered
provided retained OCR exists. They quote complete stored OCR lines, ISO capture
timestamps and capture age, with existing frame/timestamp/snippet evidence refs.
Q&A persistence uses the existing session store. Phase 7E.2 subsequently shortened
spoken wording and removed ISO timestamps from answer text; complete source OCR
snippets and original capture timestamps remain in structured citations. See
`phase7e2-concise-historical-ocr.md` for the current presentation behavior.

After the Phase 7E.1 correction, retained captures strictly preceding the question
and strictly younger than 180 seconds qualify, including a just-completed reading.
The object-history 15-second split remains unchanged. A narrower time window is respected;
queries cannot extend retention. Queries scan at most 100 matching observations,
return at most five cited captures and use the existing 1,200-character OCR
budget. No match is an uncertainty response, never proof the text was absent.

Missing/failed/skipped OCR provenance, capture-quality issues and confidence below
the existing 0.5 threshold remain explicitly uncertain. OCR is quoted rather than
repaired. Bare numbers are not confirmed as room identifiers; incomplete or
multiple room readings remain uncertain. Unrecognized wording, OCR errors and
the bounded search can prevent an answer. No physical voice/OCR accuracy trial
was performed in the initial implementation phase. The latest checkpoint
validation and remaining physical limitations are recorded in
`phase7e2-concise-historical-ocr.md`.

## Validation

- New routing/grounding tests cover both languages, verbatim text/numbers,
  citation age, literal matching, ambiguity, failure, isolation, expiry and a
  covered-camera path that forbids current camera/VLM calls.
- Shared memory-query tests cover the new text-only filter in memory and the
  positional SQL test double. Final changed-test run: **44 passed**.
- Final broader run plus the corrected added-test placement: **472 passing
  cases**, one existing failure and one existing PostgreSQL opt-in skip. The
  existing failure is
  `test_post_question_unsupported_language_mock_returns_422[ar-not certified]`:
  its English substring assertion disagrees with the existing Arabic error
  message. Reproduced independently with HEAD's unchanged `_answer_question`
  loaded only in memory; production behavior and the old test are unchanged.
- Real PostgreSQL: **11 new tests passed** against safeguarded disposable
  localhost `viewsense_test`. Tests cover bilingual retrieval beyond the recent
  20 frames, literal SQL wildcard handling, cross-session HTTP denial, uncertain
  OCR, expiry at exactly 180 seconds, session end and the existing configured
  camera-withdrawal purge API. The existing object-history and retention modules
  also passed (**27 tests**) during the integration run.
- One existing Starlette/AnyIO deprecation warning. `git diff --check` passed.

The initial consent test called the internal registry directly, bypassing the
existing HTTP purge orchestration; it was corrected to test the supported consent
API. No consent or retention behavior was changed. No production database data,
credentials, media or model weights were added to these tests or documentation.

## Restart

Stop the existing backend with Ctrl+C in its terminal, then run in PowerShell:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker start viewsense-postgres-dev
& '.\scripts\start-viewsense-postgres.cmd'
```

Keep the existing LiveKit service and clients configured as before. No frontend
rebuild or database migration is needed. No downloads, upgrades, paid APIs or
streaming changes were made. This implementation is included in the complete
Phase 7E checkpoint commit; no merge or push is included.
