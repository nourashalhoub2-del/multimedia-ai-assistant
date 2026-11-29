# Phase 7C — database evidence integrity and visual retention

Branch: `feature/db-retention-integrity`. Builds on checkpoint `d077aa8`.
Development/test PostgreSQL gates remain unchanged. No commits or pushes.

## Changes

`PostgresVisualMemory.refresh` now replaces the complete derived observation,
detections, OCR rows, embedding and provenance in one transaction. Empty,
failed and cadence-skipped results clear obsolete evidence rather than retaining
old text or vectors. Older captures, foreign-session IDs and expired rows cannot
be refreshed. Same-capture OCR enrichment preserves the original capture time
and cannot increase its deadline. A genuinely new pipeline capture can replace
a near duplicate using the existing frame-ID policy, with all fields taken from
that new capture. The frame-selection and dedup policies themselves are unchanged.

Additive migration `0008_visual_memory_integrity.sql` stores a full derived
evidence JSON snapshot, alongside the searchable child rows and pgvector column,
so empty-step providers, model versions and other provenance survive restart.
There are no images or media references. Legacy rows remain readable using
their available columns; previously unrecorded provenance cannot be recovered.
Legacy embeddings are reconstructed from their existing pgvector column.

The PostgreSQL demo launcher adds only `VISUAL_MEMORY_RETENTION_SECONDS=180`.
The original memory/bilingual launchers and all model, language, OCR, warning,
video, sampling, inference and frame-selection settings are unchanged.

## Three independent lifetimes

- **Visual evidence:** expires at `captured_at + 180 seconds` in this profile,
  regardless of processing time, reads, searches or dashboard polling. At the
  exact deadline it is excluded before ranking, pagination or semantic search.
  Frame-list and Q&A-context frame reads use the same capture-time cutoff.
  A shorter stored deadline is also honored by visual-memory retrieval.
- **Sessions:** visual expiry does not end sessions, revoke credentials or
  disconnect participants. Existing session TTL and metadata retention settings
  remain unchanged (defaults: 7200-second session TTL and 3600-second metadata
  retention after the later of expiry/end).
- **Q&A history:** completed questions, answers and their static citations remain
  session history. They are not renewed observations or live retrieval evidence.
  Visual cleanup does not delete them; the existing session metadata purge
  eventually removes them through its foreign-key cascade.

An independent cleanup worker uses its own PostgreSQL connection. It sweeps on
startup and every five seconds, deleting expired visual rows, their cascading
detection/OCR rows, pgvector/snapshot embeddings, and expired frame-store JSON.
It does not depend on new frames, dashboard activity or the session-cleanup
worker. SQL deletion is transactional. Application connections use autocommit
outside explicit write transactions, preventing an earlier read from leaving
subsequent evidence writes inside an uncommitted transaction across restart.

Retrieval exclusion is immediate; physical deletion is on the next successful
sweep (normally within five seconds). When the backend is stopped or the DB is
unavailable, physical deletion waits for recovery; startup cleanup catches up.
Existing capture-time cutoffs also bound pre-7C rows with longer stored TTLs.

## Validation

**196 passed, 1 skipped, 1 existing deprecation warning**, 62.64 seconds.
This includes **43 PostgreSQL tests**, real local OpenCLIP semantic tests,
migration safety/runner tests, visual-memory wiring, and unchanged near-duplicate,
OCR-freshness and current-frame-selection regressions. The skip is an old
discoverability stub pointing to the real PostgreSQL suite; no PostgreSQL suite
tests were skipped. All DB tests used safeguarded disposable `viewsense_test`,
with explicit opt-in, localhost allowlist and matching database fingerprint.

New coverage verifies 179.999/180-second boundaries, delayed processing,
non-renewing duplicate refresh and dashboard-style reads, complete payload parity
with memory, empty/skipped OCR, vector replacement/removal, failed-write rollback,
legacy rows, foreign-session rejection, automatic physical cleanup and active
session/Q&A preservation. The independent backend-process restart test now uses
the 180-second profile and verifies the persisted deadline after restart.
Tests use deterministic clocks for expiry; no three-minute physical phone replay
or new latency benchmark was performed.

Migration planning and dry-run passed. Only additive 0008 was applied to the
verified `127.0.0.1:5433/viewsense_dev` target. All eight migration checksums were
then verified, with session/observation/Q&A counts unchanged: `(1, 0, 0)` at that
check. No resets, checksum rewrites or volume deletion were used.

An initial run passed 163 tests and exposed three migration-runner expectations
hardcoded to seven files; those now follow the actual migration list. Existing
historical PostgreSQL fixtures explicitly inject their observation clock or use
coherent capture/processing timestamps, so expiry tests do not depend on today's
date. The final run above passed after these updates.

## Restart

Stop the existing backend with Ctrl+C in its owning terminal. Keep LiveKit
running. Migration 0008 is already applied on this local installation:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
docker start viewsense-postgres-dev
& '.\scripts\start-viewsense-postgres.cmd'
```

The private development URL remains in ignored `.env`; disposable test settings
remain in ignored `.env.phase7b-test`. Use the reproduction recipe in the Phase
7B report to run PostgreSQL tests with the safety gates, adding
`tests/integration/postgresql/test_visual_retention_integrity.py` if selecting
individual modules. Migrations must be applied before starting this code against
any other development database. Existing migration files 0001–0007 are unchanged.

## Deferred work and privacy design

No image persistence, face blurring, face recognition, historical-text routing
or frame-selection changes were implemented. Future image persistence must
select useful images, anonymize them by blurring detected faces before saving,
require consent and process locally only. Face recognition is prohibited.
Physical semantic search and generative-VLM verification remain separate work.
The Phase 7B Samsung/dashboard results remain historical evidence; they were not
rerun or expanded in this phase. No paid APIs, downloads, dependency changes,
production enablement, commits or pushes were performed.
