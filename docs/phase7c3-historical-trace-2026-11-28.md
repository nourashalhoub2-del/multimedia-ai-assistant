# Phase 7C.3 — trace the physical historical-evidence rejection

## Retained physical evidence

Read-only `viewsense_dev` inspection at 16:38:45 Beirut confirmed
`historical_presence_uncertain`, zero references, at 16:31:26, 16:31:56,
16:32:10, **16:32:42.794783**, 16:34:11 and 16:34:29. The reported book rows
had already expired; retained observations were newer captures. No confidence,
quality or provenance can be inferred for those expired books. The question
records retain decisions, not rejected candidates. No retained per-stage trace
was available to establish why the physical book evidence was rejected.

No new retrieval, ingestion, model, retention or grounding correction is made.
Prior Phase 7C changes remain untouched except diagnostic hooks. The physical
failure remains unresolved pending one instrumented Samsung run.

## Complete retrieval path

1. Authenticated dashboard history uses `VisualMemory.query`, scoped to the
   authorized session. SQL applies capture-based retention, stored expiry,
   label/text/time filters, cursor and page limit. It does not require 0.70
   detection confidence or clear capture quality. Current overlays use a separate
   `current=true` transient-cache path and do not establish stored history.
2. Q&A loads the session store's latest 20 retained frames. Historical intent
   bypasses current-frame wait, preview merge and current-scene filtering.
3. The planner classifies intent/target using canonical labels plus recent
   vocabulary. A named historical object uses a label query, five candidates,
   excluding the latest 15 seconds. It does not require embeddings or a current
   image anchor. A 21-second-old capture is outside that exclusion.
4. PostgreSQL applies the same session/expiry/profile rules as dashboard history.
   Reconstruction verifies evidence JSON session, frame ID and capture timestamp
   against the relational observation. Label index and evidence JSON confidence
   are separately visible in the trace, exposing any disagreement.
5. Q&A merges by frame ID/capture timestamp and pins retrieved matches. Grounding
   keeps eight frames, prioritizes history, drops stale/future/out-of-window
   evidence, and trims detections below 0.35. The provider logs its actual final
   current/historical IDs; preliminary orchestration selection is also visible.
6. Historical presence requires a target detection at >=0.70, observed detection
   (`ok` or legacy unknown), and no historical capture quality issues. A quality
   flag on the current black frame does not itself reject an older clean frame.
   Otherwise the trace reports weak matches, lack of reliable history, missing
   target and retrieval failures leading to the final uncertain answer.

## Temporary local diagnostics

Enable only with `VIEWSENSE_HISTORY_TRACE=1` and `APP_ENV=development` or `test`.
The existing launcher sets development mode and inherits the trace flag.
Disabled by default; production mode refuses it. Output uses the existing local
diagnostic stderr logger, with `history_trace` JSON lines. No new API or database
write is added. Expired-row content is omitted. Each extra diagnostic SQL read
is session-scoped, bounded to the latest 100 rows and isolated in a transaction;
scan truncation is explicitly reported. Extra queries are diagnostic only.

Stages: `dashboard_current_observations` (transient display),
`dashboard_observations` (stored history), `recent_store`, `retrieval_plan`,
`postgres_query`, `postgres_rebuilt`, `rebuild_rejection`, `retrieved_candidates`,
`assembled_context`, `selection`, `grounded_selection`, `historical_grounding`,
`historical_uncertainty`, `answer`. Trace/retrieval errors report exception types.

Match `session_ref` between dashboard and Q&A. Match `request_id` within one Q&A;
dashboard queries have no Q&A request ID. Compare frame IDs **and capture times**.
SQL lines show original recorded time, capture, expiry, profile cutoff, query
bounds, label match, relational/JSON detections, confidences, quality, provenance,
embedding presence and per-row rejection reasons. Subsequent stages explain
budget/freshness/confidence/quality decisions and final citations. Adapter frames
retain statuses but omit full pipeline provenance by design; inspect the earlier
store/PostgreSQL stage for provider/version details.

Never logged by these hooks: question text, OCR text, raw images, audio, vectors,
credentials or raw session IDs. Diagnostic files contain derived scene metadata;
keep them local and delete after investigation. Disabling the flag stops new
trace output; it does not delete an existing log.

## Restart and physical capture instructions

Stop the backend with Ctrl+C in its owning terminal. Leave LiveKit running.
Run in PowerShell from the repository root:

```powershell
Set-Location 'C:\Users\HP\Desktop\multimedia-ai-assistant'
$env:VIEWSENSE_HISTORY_TRACE = '1'
& .\scripts\start-viewsense-postgres.cmd 2>&1 | Tee-Object -FilePath .\tmp\phase7c3-samsung.log
```

Create a new Samsung session and open its dashboard evidence timeline. Show
laptop, then stationary book; repeat the historical laptop checks, wait for
laptop expiry, cover the camera, and ask the historical book question. Keep the
dashboard book filter refreshed around the question and repeat once. Confirm
`history_trace` lines appear: normal `question_diagnostics` alone is insufficient.
Keep `tmp/phase7c3-samsung.log` for inspection immediately after the failure;
its captured metadata survives the original observation's normal TTL. Dashboard
timestamps are Beirut time; JSON capture timestamps are UTC (+2 hours Beirut).

After capture, stop the backend with Ctrl+C, then restart without diagnostics:

```powershell
Remove-Item Env:VIEWSENSE_HISTORY_TRACE -ErrorAction SilentlyContinue
& .\scripts\start-viewsense-postgres.cmd
```

## Changed files and verification

New `backend/app/services/questions/history_trace.py`; diagnostic hooks only in
question orchestration, PostgreSQL visual memory, evidence selection, grounded
provider and dashboard observation API. New diagnostic integration tests in
`backend/tests/integration/postgresql/test_historical_trace.py` verify defaults,
production exclusion, label routing, SQL rejections, confidence/quality reasons,
dashboard comparison, absent embedding independence, privacy and identical
traced/untraced answers at 21 and 81 seconds. They use only disposable
`viewsense_test` with existing opt-in/localhost/fingerprint gates.

Validation: **46 passed**, one existing Starlette/AnyIO deprecation warning;
`git diff --check` passed. Includes diagnostic integration, historical retrieval,
retrieval router and live-frame/privacy regressions. Synthetic cases validate
instrumentation, **not resolution of the physical Samsung failure**. No model or
dependency changes, downloads, paid services, commits or pushes.
