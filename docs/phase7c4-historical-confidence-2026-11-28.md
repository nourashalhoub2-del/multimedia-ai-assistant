# Phase 7C.4 — confirmed historical confidence mismatch

## Physical trace findings

Parsed the complete UTF-16 `tmp/phase7c3-samsung.log`: **1,065 history trace
events, zero parse failures**. Correlated every stage for these physical requests:

| Beirut answer time | Request ID | Retrieved book captures | Latest book age |
|---|---|---:|---:|
| 16:56:45 | 6d8c2073-3f0b-4b4e-a7f4-01f8df3e02cd | 5 | 69.496634 s |
| 16:57:08 | 47805233-22af-45c6-9355-005d215d0636 | 5 | 92.461528 s |
| 16:57:22 | f1d24284-4f47-4e94-8544-5e8d2a0094bd | 5 | 106.874162 s |

All three requests correctly routed to historical `book` label retrieval with
semantic retrieval disabled. PostgreSQL returned and rebuilt the same five
captures; all five reached the provider's final eight-frame selection. Their
book confidences, newest first, were **0.40730714797973633, 0.4710923135280609,
0.3658362627029419, 0.35352563858032227, 0.47862520813941956**. All had successful
detection, clear quality metadata, embeddings and pipeline/detector provenance.
SQL predicates rejected none of these matches. The latest book capture was
16:55:36.019631, with expiry 16:58:36.019631.

Every book's final rejection was exactly `below_historical_confidence`. Three
additional dark historical captures were rejected for capture quality and
missing target. `retrieval_notes` was null, `no_reliable_history` false,
`target_missing` false and `weak_match` true. The resulting answer was
`historical_presence_uncertain`, zero citations. Context budget dropped 13
other frames, not the five book matches. Neither retention, current black
frames, missing embeddings nor transient caches caused these three failures.

## Targeted answer change

Changed only `GroundedTemplateProvider` historical named-object answer policy:

- **>=0.70:** existing affirmative answer and `historical_object_seen` remain.
- **0.35 to <0.70:** an eligible historical match produces
  `historical_object_possible`, **high** uncertainty and one actual citation.
  English: “I may have seen a book earlier (... ago), but the detection
  confidence was low, so I can't confirm it.” Arabic uses equivalent explicitly
  uncertain phrasing. Uncertainty metadata also reports the possible sighting.
- **Below 0.35**, poor-quality captures, failed/skipped detection, current-only
  matches, unavailable/expired evidence: existing uncertainty remains. Absent
  targets keep the existing bounded non-detection response.

The rule is label-independent. Localized formatting uses the existing label
display system; no query vocabulary or aliases were expanded. Strong evidence
takes precedence. Among eligible possible matches, cite the single highest
confidence capture, breaking ties by newest capture and frame ID. Do not sum
scores, multiply probabilities or claim multiple independent confirmations.
Distinct frame IDs/timestamps alone cannot establish independent evidence;
stationary frames and repeated detection mistakes can be correlated. Repeated
or duplicate captures therefore never upgrade a possible sighting to confirmed.

Diagnostics retain `accepted` as strong-confirmation eligibility and now add
`possible` and `tier` (`confirmed`, `possible`, `unusable`). A
`below_historical_confidence` reason identifies rejection for strong confirmation;
`possible=true` now explains the usable lower-confidence tier.

Detector thresholds, current-scene answers, models, OCR, warnings, inference
scheduling, retrieval/context limits, retention and session isolation were not
changed. SmolVLM's existing structured-answer gate also uses the template; its
existing wrapper reason code is preserved. No model inference is added.

## Tests and files

Added `backend/tests/test_historical_confidence.py` for confidence boundaries,
quality/provenance restrictions, absent/current/stale evidence, strong priority,
and repeated/same-ID/same-capture/distinct-capture non-promotion. It tests the
localized confidence policy for every existing display label with an explicitly
resolved target, independently of existing query alias limitations.

Added `backend/tests/integration/postgresql/test_postgres_historical_confidence.py`
to replay all five captured confidences and all three physical question ages
through real PostgreSQL and authenticated HTTP, in English and Arabic. It checks
five dashboard matches, a single uncertain citation, expiry and foreign-session
exclusion. Existing historical retrieval, diagnostic and structured-provider
tests were updated for the intentionally changed lower-confidence behavior.

Validation includes these tests plus bilingual intent/routing, current-specific
answers, grounding, historical retrieval, diagnostics/privacy and PostgreSQL
retention integrity. Only disposable `viewsense_test` was modified, using the
existing localhost/opt-in/fingerprint gates. The physical log was read only;
no development database records were changed. Final result: **502 passed**, zero
failures/skips, one existing Starlette/AnyIO deprecation warning, in 31.78 s.
`git diff --check` passed.

## Restart and remaining validation

Stop the backend with Ctrl+C; keep PostgreSQL and LiveKit running. In PowerShell:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
Remove-Item Env:VIEWSENSE_HISTORY_TRACE -ErrorAction SilentlyContinue
& .\scripts\start-viewsense-postgres.cmd
```

At implementation completion, the changed answer had been validated through
automated replay and physical revalidation was pending. The latest user-reported
Samsung validation is now **6/7 passed, zero failures**, with the Arabic historical
book question untested. Dashboard confirms book and laptop answers with
**Evidence: 1**, expired observations excluded, covered-camera historical retrieval
and acceptable response times. See the [complete Phase 7C checkpoint](phase7c-checkpoint-2026-11-28.md)
for the saved status. Arabic templates retain the project's existing
draft/native-review status. Saving the checkpoint runs no additional tests and
makes no functional or performance changes; no merge or push is performed.
