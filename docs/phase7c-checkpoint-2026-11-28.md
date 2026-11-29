# Phase 7C checkpoint — retention and historical evidence integrity

Branch: `feature/db-retention-integrity`. This checkpoint preserves the validated
Phase 7C–7C.4 implementation and records the latest user-reported Samsung results
on 2026-11-28. Saving it introduces no functional or performance changes.

## Preserved implementation

- Capture-based 180-second rolling visual retention in the PostgreSQL profile,
  immediate retrieval exclusion at expiry, and independent automatic cleanup.
  Visual expiry does not end active sessions or renew evidence through reads.
- Atomic PostgreSQL refresh of complete derived evidence, detections, OCR,
  embeddings and provenance; additive migration `0008_visual_memory_integrity.sql`.
  Same-capture enrichment cannot extend expiry; obsolete derived fields are cleared.
- Historical object matches retain priority within the existing grounding budget,
  including matches already present in the recent-frame page.
- Duplicate-frame protection preserves reliable earlier evidence when a similar
  new capture loses labels, has poor quality or lacks successful detection.
- Graded historical answers: eligible detections at confidence >=0.70 can confirm;
  0.35 to <0.70 yield an explicitly uncertain possible sighting with one citation.
  Repeated captures never combine into a stronger confidence tier. Expired,
  foreign-session, poor-quality and failed-detection evidence remain excluded.
- Local diagnostic instrumentation is opt-in through `VIEWSENSE_HISTORY_TRACE=1`
  in development/test, disabled by default and refused in production. Diagnostic
  output stays local and is excluded from this checkpoint.

## Recorded automated validation

Latest completed validation: **502 passed, zero failures/skips**, one existing
Starlette/AnyIO deprecation warning, in 31.78 seconds. This is the Phase 7C.4
implementation result, not a new test run while saving this checkpoint. It covers
confidence tiers, bilingual routing, historical retrieval, diagnostics/privacy,
grounding and PostgreSQL retention integrity. No additional tests were run.

## Physical Samsung validation

Latest user-reported result: **6/7 passed, zero failures, one untested**. The
untested check is the **Arabic historical book question**. No individual mapping
of all seven checks was supplied; no further outcomes are inferred.

Dashboard validation confirms book and laptop answers with **Evidence: 1**,
expired observations excluded, historical retrieval with the camera covered,
and acceptable response times. These are physical observations reported by the
user, not a new phone replay or latency benchmark performed while saving.
They supersede the earlier reports' pending English physical revalidation notes.

Arabic historical book validation remains outstanding. Arabic templates retain
their existing draft/native-review status. Earlier phase reports preserve the
investigation chronology and their then-current results; this checkpoint records
the latest overall status.

## Saved files and exclusions

The checkpoint includes the relevant backend source, PostgreSQL migration,
regression/integration tests, PostgreSQL launcher retention setting, and Phase
7C–7C.4 reports. Detailed implementation evidence is in:

- [Phase 7C](phase7c-retention-integrity-2026-11-28.md)
- [Phase 7C.1](phase7c1-historical-retrieval-2026-11-28.md)
- [Phase 7C.2](phase7c2-covered-camera-2026-11-28.md)
- [Phase 7C.3](phase7c3-historical-trace-2026-11-28.md)
- [Phase 7C.4](phase7c4-historical-confidence-2026-11-28.md)

Excluded: `.env` files, credentials, database data, model files, diagnostic logs,
private assets, `tmp/`, and unrelated earlier model investigation results.
No dependencies were installed, services restarted, database operations performed,
performance optimizations made, branches merged or changes pushed while saving.
