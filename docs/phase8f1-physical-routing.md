# Phase 8F.1 physical routing correction

Read-only inspection confirmed the running provider was `local_smol`; selective
scenes, historical scenes and scoped four-thread flags were all `true`.
Capabilities reported 128 submissions and 128 consent/session denials, with no
stored JPEGs reported. No unexpired stairs detections remained: original physical
confidence scores cannot be recovered or inferred from repeated answers.

Both reported current-description phrases failed the narrow allowlist. They now
qualify without changing quality, freshness, grounding, 32-token or six-second
limits. “Describe the sin you saw earlier” already qualified because “describe”
is a description cue; no transcription substitution was added.

General English history previously accepted .35 detections as assertions and
deduplicated age-decorated strings, allowing repeated labels. It now chooses one
actual capture per object, preserves original confidence, and marks scores below
the existing .70 historical-confirmation boundary as possible/high uncertainty.
Arabic, targeted history, OCR, counting, warnings and detector thresholds remain.

History now distinguishes consent/session denial, absent JPEG, expiry, deletion,
quality, detection failure, capture mismatch and decode/storage errors. API,
history, diagnostics and dashboard expose generation route reasons. Capabilities
exposes the three configured flags, not a claim of generation success.

Restart from repository root: stop the existing backend with Ctrl+C, then:

```powershell
cmd /d /c scripts\start-viewsense-generative-demo.cmd
```

In another terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/capabilities | Select-Object answer_provider,generative_scene_config,storage_metrics
npm --prefix frontend/dashboard run dev
```

Keep existing PostgreSQL/LiveKit running. No mobile rebuild: create a new Samsung
session, explicitly enable image storage before capturing, pair dashboard, repeat
both current phrases, then wait 30 seconds and ask the historical phrase. Retention
remains 180 seconds. Previously denied captures are not restored retrospectively.
No new physical generation success is claimed.

Validation: 402 focused backend checks; 44 PostgreSQL checks (one real-model
test deselected); 141 dashboard tests and build passed. Stable launcher hash
still matches Phase 8E. No models, dependencies, timeouts, commits or pushes changed.
