# Phase 7E.1 — historical OCR intent and persistence correction

Branch: `feature/historical-text-retrieval`; included in the complete Phase 7E
checkpoint. Latest validation is recorded in `phase7e2-concise-historical-ocr.md`.

## Confirmed causes and scope

The exact Samsung questions `What text did you read before?` and `What text did
you see earlier?` already classify as historical text, with no literal lookup
target. Their reported failure is not reproduced as an intent misclassification.
Three independently reproducible eligibility/persistence defects were found:

1. Phase 7E reused the object-history 15-second exclusion window. A successful
   reading five seconds earlier was therefore unavailable as historical text.
2. Explicit Read Text refreshed existing rows only. A successful progressive
   preview read could return text without inserting a retained observation;
   `_resolve_stored_frame` can return an ephemeral cache entry, so its result
   did not prove persistence. Later cadence-skipped pipeline output could also
   overwrite the same capture's explicitly completed OCR.
3. Similar-frame refresh protected object labels but ignored reliable OCR.
   A later capture with skipped, failed, empty or changed OCR could replace the
   old OCR observation instead of retaining it at its original timestamp.

`What is the number of the room?` genuinely matched generic `number of` counting.
English and Arabic room-identifier cues now take the current OCR route; plural
room/object-count questions retain counting. Additional natural historical and
explicit current-time variations are covered. General text history stays
separate from literal quoted word/phrase lookup.

## Corrections and preserved safeguards

- Historical OCR accepts retained captures preceding the question even within
  15 seconds, without changing the 180-second retention boundary, object-history
  selection or current-camera input-age safeguards.
- Explicit Read Text inserts/updates derived metadata after existing active
  session/camera-consent and capture checks. Empty completed OCR is also retained
  so it is not repeatedly reprocessed. No RGB/image persistence is added.
- Same-ID, same-timestamp completion retains observed OCR when the pending
  pipeline stage was skipped. Full detection/embedding completion still updates
  that exact capture. OCR is never copied to a different capture.
- Near-duplicate refresh cannot erase an observed, quality-clean OCR reading
  at the existing minimum confidence. Changed/skipped/unreliable new captures
  receive separate observations. Original expiry is not renewed by lookup.
- Existing confidence, quality, provenance and uncertain-room-number rules
  remain. Answers quote exact stored lines and cite capture ID/time/age; no
  missing text is invented. Covered-camera historical retrieval stays independent
  of current frames/VLM. Session isolation, consent purge and stored-image
  processing remain unchanged.
- Existing opt-in history tracing now reports aggregate candidate/citation
  counts and confidence/quality/provenance/budget uncertainty reasons without OCR
  text, questions, tokens or media. Enable `VIEWSENSE_HISTORY_TRACE=1` only in
  development/test for a new controlled diagnostic session.

The failed physical session's actual OCR confidence/quality and capture timing
were not provided. These are confirmed code defects and synthetic reproductions,
not proof of each rejection in that historical session. Successful Read Text
still does not establish error-free OCR or a reliable room-number interpretation.

## Validation

Focused routing, current/historical OCR, ingestion, object-history confidence,
targeted-answer and memory-query suite: **488 passed**, plus **1 passed** for the
final content-free trace test. A fresh workspace `--basetemp` was required because the
default Windows pytest temporary directory was inaccessible. No production
configuration was changed to solve this test environment issue.

Real PostgreSQL tests use only the existing gated disposable localhost
`viewsense_test`: explicit Read Text HTTP → persisted OCR → historical question
works in English and Arabic after five seconds and a later OCR-skipped capture,
then expires at exactly 180 seconds. Existing object-history/retention tests also
pass. Final PostgreSQL result: **43 passed**, no failures or skips, in 10.90 s.
The exact current room-number question returns stored OCR with a citation rather
than an object count. `git diff --check` passed. One existing Starlette/AnyIO
deprecation warning remains.

## Restart

Stop the backend with Ctrl+C in its owning terminal, then:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker start viewsense-postgres-dev
& '.\scripts\start-viewsense-postgres.cmd'
```

No migration or frontend rebuild is required. No Whisper/model, streaming,
reliability-threshold or dependency changes; no downloads or pushes.
