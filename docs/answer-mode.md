# Answer mode for the final demonstration

The stable launcher defaults to `VLM_PROVIDER=grounded`. YOLO-World object
detection, bilingual PaddleOCR, OpenCLIP embeddings and Whisper speech recognition
provide AI-derived evidence; the answer layer formats that evidence into bounded
English/Arabic responses. Grounded answers are deterministic templates, not
generative VLM output. They reduce unsupported object descriptions and avoid the
additional CPU generation delay; detector, OCR and transcription errors remain
possible.

SmolVLM-256M is optional and experimental. In the calling PowerShell terminal:

```powershell
$env:VLM_PROVIDER = 'local_smol'
$env:SMOL_VLM_MODEL_PATH = 'C:\viewsense-models\smolvlm-256m-instruct'
.\scripts\start-viewsense-generative-demo.cmd
```

Supply the other portable launcher inputs described in the README. Use existing
local weights only. The experimental wrapper retains the existing scoped-thread
and selective-scene options; image storage still requires explicit user consent.
To return to stable mode, set `$env:VLM_PROVIDER = 'grounded'` and use
`scripts/start-viewsense-postgres.cmd`. Model readiness or a template fallback
does not count as successful generation.

Saved experimental results (not rerun for this review):

| Evidence | Observed result |
|---|---|
| [Phase 8E](phase8e-final-discrepancy.md) | 2/4 accepted answers; two returned templates |
| [Phase 8F.3](phase8f3-contextual-integration.md) | 0/6 accepted; two timeouts |
| [Phase 8F.4](results/phase8f4-evidence-enrichment.json) | 0 full generations, 1 partial verified enrichment, 5 templates |

These are different experiments, not totals to add together. There is no
accepted physical Samsung SmolVLM generation documented. Arabic generation is
unsuitable for the final demonstration. The earlier reported 20/20 physical run
used grounded mode and is not generative-model validation.

Two sentences for the professor:

“Our system uses AI models for object detection, bilingual OCR, speech recognition
and semantic retrieval, then produces answers grounded in that evidence.
SmolVLM is an optional experimental answer generator because our CPU experiments
showed extra latency and frequent rejected or fallback outputs, so the final
demonstration uses the more predictable grounded answer mode.”
