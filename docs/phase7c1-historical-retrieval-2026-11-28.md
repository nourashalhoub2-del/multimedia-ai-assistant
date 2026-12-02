# Phase 7C.1 — historical book retrieval inconsistency

Branch: `feature/db-retention-integrity`. Preserves the existing uncommitted
Phase 7C implementation. This follow-up changes only question orchestration,
adds PostgreSQL regression tests and records the investigation. No new migration
or profile changes are needed.

## Physical report

The user confirms Samsung validation of 180-second retention, laptop expiry,
dashboard filtering, OCR, detection and acceptable response times. The new
failure report is a book at 15:05:10, historical questions at 15:06:42 (+92 s)
and 15:07:03 (+113 s), with expected expiry 15:08:10 (+180 s). The book remained
visible through dashboard filtering. These physical observations are user
reports; no additional Samsung run or latency benchmark was performed here.

## Proven candidate-loss defect

Both dashboard filtering and targeted historical Q&A use the same session-scoped
`VisualMemory.query` label filter. PostgreSQL enforces the same stored expiry
and profile capture-time cutoff. The book label is recognized even when absent
from recent detections, through the existing canonical vocabulary.

Historical Q&A first loads the latest **20** frame records, then retrieves up to
**5** object-matched observations. Its planner excludes the most recent **15 s**
from historical label retrieval; the grounding history window is **30 minutes**,
and PostgreSQL further limits available evidence to the **180-second** profile.
Neither historical window excludes an otherwise valid 92/113-second-old book.
Rows are ordered newest first, with existing keyset/session rules unchanged.

The defect occurs after the label query: `_retrieve` discarded a matching frame
if its ID was already in the recent-20 page. That also discarded its matched
selection priority. The unchanged **8-frame** grounding budget then selected
newer unrelated historical frames and dropped the book. Dashboard filtering
does not perform that recent-page de-duplication or answer-context selection.

Before the fix, PostgreSQL/HTTP regressions reproduced false negative answers
with 9 or 19 newer unrelated observations, while 25 newer observations passed:
the book outside the recent page retained its retrieval priority. A poor-quality
unrelated burst also reproduced insufficient-evidence behavior. This establishes
a retrieval defect independent of speech transcription or retention extension.

Original physical capture confidence/provenance was not supplied. The reproduction
uses a clear book at confidence 0.9; it does not establish that every aspect of
the original phone capture met the grounding thresholds.

## Narrow fix and preserved safeguards

Historical matches now retain their existing question-matched priority even
when already recent. Context assembly de-duplicates by frame ID **and capture
timestamp**, so a single capture is not counted twice. Other retrieval intents
retain their prior recent-page behavior. The selection policy and all numerical
limits remain unchanged.

Dashboard visibility alone still does not establish reliable Q&A evidence.
Historical affirmation still requires a matching detection at **0.70 or higher**,
an observed detection stage and no quality issues. Low-confidence, blurry or
failed evidence remains uncertain. Current-only detections do not prove history;
foreign-session observations cannot supply an answer. No label, grounding,
quality, retention, speech, model, warning or scheduling safeguards were loosened.

## Regression tests

`backend/tests/integration/postgresql/test_historical_book_retrieval.py` uses real
PostgreSQL stores and authenticated HTTP dashboard/Q&A routes, with synthetic
metadata and test-only providers:

- Book among 9, 19 or 25 newer unrelated observations, queried at +92 and +113 s.
- Insufficient-evidence/negative-citation timeline with changing unrelated frames.
- At +180 s the book disappears from both dashboard and Q&A before physical
  deletion; cleanup removes it while its session remains active.
- Weak, very weak, blurry and failed book detections remain uncertain.
- A book in another session cannot answer this session's question.
- Identical PNG pixels at a genuinely new +181-second capture are decoded,
  detected, embedded and stored after cleanup; semantic retrieval returns the
  new observation with its genuine timestamp. No ingestion defect was reproduced,
  so production ingestion code is unchanged.

Initial focused result after the retrieval fix: **171 passed**, one existing
Starlette/AnyIO deprecation warning. The final PostgreSQL and related routing run
is recorded below. Tests use only safeguarded disposable `viewsense_test`, with
explicit opt-in, localhost allowlist and the matching database fingerprint.
No real development/session data is reset or used by these tests.

Final result: **214 passed, zero failures/skips**, one existing deprecation
warning, in 49.73 seconds. This includes all **56 PostgreSQL integration tests**
(including real local OpenCLIP, retention and restart coverage) and **158**
bilingual intent, targeted-answer and retrieval-routing regressions.
`git diff --check` passed. Only the orchestration file above, the new regression
module and this report were changed for Phase 7C.1; prior Phase 7C work remains.

## Restart

Stop the running backend with Ctrl+C in its owning terminal; keep LiveKit running.
The Phase 7C migration is already installed locally. No migration is added here:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker start viewsense-postgres-dev
& '.\scripts\start-viewsense-postgres.cmd'
```

No paid services, downloads, dependency upgrades, commits or pushes were used.
