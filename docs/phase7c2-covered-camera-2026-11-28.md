# Phase 7C.2 — covered-camera historical retrieval

## Development database and retained logs

Read-only inspection of `viewsense_dev` confirmed the three successful laptop
questions, subsequent laptop non-detection, and the exact 16:03:43 Beirut book
question with `historical_presence_uncertain` and zero references. The 16:03:18
laptop answer still cited a book captured at 16:02:22.876297. These citations
retain labels/timestamps, not confidence or provenance. The original book row
has expired; its confidence, quality and refresh sequence cannot be recovered.
Available `tmp/phase7b-demo.*.log` files contain startup/health information,
not the reported question's selection trace. No development records were changed.

The remaining observation rows had original `recorded_at` times several minutes
before their latest `captured_at`, dark/blurry provenance and no detections.
This demonstrates refresh activity, but does not prove how the expired book
was lost. No physical Samsung replay was available.

## Current camera quality

Historical orchestration bypasses current-scene filtering and the provider's
current-frame quality gate. No global black-camera Q&A gate was found or added.
An actual black PNG through authenticated HTTP ingestion, Pillow quality
analysis and PostgreSQL now leaves an 81-second-old reliable book answerable.
The embedder is synthetic and deliberately collides with the book vector;
this proves storage behavior, not a real OpenCLIP collision rate.

## Book confidence, provenance and duplicate refresh

Confirmed by three failing PostgreSQL regressions before the fix: near-duplicate
matching checked only embedding distance. Refresh then replaced all prior
derived evidence in both stores. A similar dark, empty or failed capture could
erase a reliable book before its retention deadline. Retrieval cannot recover
the overwritten label. This is a reproduced defect, not conclusive attribution
of the expired physical incident.

`backend/app/services/vision/ingestion.py` now refuses that merge when a clean,
observed capture has labels at confidence >= 0.70 and the replacement loses
one of those reliable labels, has quality issues or lacks successful detection.
The new capture follows normal storage with its own identity; old evidence
keeps its original capture timestamp and expiry. Both semantic-search and
recent-store fallback matching use the guard. Matching stationary scenes
still refresh from genuinely new analyzed captures. No cached labels are copied.

## Historical candidates and final context

The existing session-scoped label query excludes the latest 15 seconds, keeps
five matches and pins them into the eight-frame grounding budget. Phase 7C.1's
recent-page priority fix remains intact. Reliable historical affirmation still
requires matching confidence >= 0.70, observed detection and no quality issues.
No retrieval, answer-template, model or numerical policy changes were made.

## Dashboard versus answer eligibility

Dashboard label matches alone do not establish reliable Q&A evidence. Existing
weak-confidence, blurry, failed-provenance and foreign-session regressions still
pass. The new tests check agreement for reliable preserved evidence and removal
at the unchanged 180-second capture-based deadline.

## Validation

Added four cases to
`backend/tests/integration/postgresql/test_historical_book_retrieval.py`:
three laptop -> stationary book -> similar empty/degraded capture timelines,
plus a real black-PNG HTTP ingestion case. Timelines check laptop answers at
30/90/120 seconds, laptop expiry, genuine book refreshes, an 81-second-old book
answer while a degraded capture is current, exact citations and book expiry.

Before fix: three timeline cases failed because the book was overwritten.
After fix: all four additions pass against disposable `viewsense_test`, using
the existing opt-in, localhost and fingerprint safety gates.

Final broader run: **156 passed, one existing failure** across PostgreSQL
historical/retention integrity, image similarity, routing, grounding and frame
ingestion. `test_history_filtered_by_target` expects obsolete wording, while
the provider correctly affirms the target. An earlier workflow run was
**47 passed, one existing failure**: `test_object_specific_history_and_never_invented`
expects an affirmation from its uniform blurry image fixture. Both failures
were independently reproduced with the new guard disabled; neither test uses
embedding duplicate refresh. They were left unchanged. `git diff --check` passed.

Only ingestion, the existing historical regression module and this report were
changed for this follow-up. Prior uncommitted Phase 7C/7C.1 work was preserved.
No dependencies, models, downloads, paid services, commits or pushes were used.
Restart the backend using the existing launcher before physical revalidation.
