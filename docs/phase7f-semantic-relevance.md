# Phase 7F — semantic relevance

Complete checkpoint saved on 2026-11-29 for branch
`feature/semantic-search-validation`. This checkpoint preserves the implemented
Phase 7F source, evaluator, tests and synthetic results without further
functionality changes or optimization.

## Embedding check

Launcher-selected local ViT-B-32 state dictionary: 605,219,813 bytes;
SHA256 `1bd3c7172de5b207ceac554f5ab5266166f3b9baccc9af5989bc801016d080ad`.
Training-source identity is unverified. Image/text vectors: 512 dimensions,
unit norms within 1.1e-7. Preprocessing: RGB, bicubic resize224, center crop224,
OpenAI normalization. PostgreSQL/Python cosine discrepancy: 3.79e-8.
The old `(cosine+1)/2` display inflated apparent relevance; 62% meant cosine0.24.

## Quality check

Nearest-neighbour retrieval ignored stored quality flags. Search now excludes
dark, severe-blur and overexposure flags, retaining explicitly qualified mild blur.

## Top-K check

Previously always requested12 without relevance filtering. Bounded vector,
label and OCR candidates now receive corroboration-first ranking. Label-free
matches must beat generic scene descriptions using identically templated CLIP
prompts. Numeric identifiers require OCR. No numerical confidence cutoff.
Authenticated thumbnails reuse existing capture-bound image leases.

## Evaluation

31 manually reviewed nonprivate fixtures; controlled stored annotations,
real OpenCLIP. Usable relevance excludes degraded object captures. P@3 always
divides by3. Eight positive queries; two absent queries excluded from averages.

| Query | P@3 before→after | RR before→after |
|---|---|---|
| laptop | .333→1 | .5→1 |
| cup | .333→.667 | .333→1 |
| chair | .333→1 | .5→1 |
| book | 0→.333 | .167→1 |
| keyboard | .333→.667 | .5→1 |
| drinking | .333→.667 | .5→1 |
| sitting | .667→1 | 1→1 |
| ROOM204 | 1→1 | 1→1 |

Mean usable Precision@3: 0.417→0.792; MRR: 0.563→1.000.
Presence-only Precision@3: 0.833→0.792
(abstentions); MRR .896→1. Unrelated elephant/ocean:12→0 each.
Without labels/OCR: .583 P@3, .750 MRR; bookshelf missed.

## Physical validation

Operator-reported physical screenshots confirm improved laptop, cup and chair
retrieval, partial keyboard relevance, and working authenticated stored-image
thumbnails. These observations supplement the synthetic evaluation; they do not
establish complete physical evaluation or independently measured physical
Precision@3/MRR. Private screenshots are not included in this checkpoint.

## Preserved behavior and remaining limitations

The checkpoint preserves the verified OpenCLIP image/text embedding pipeline,
PostgreSQL cosine similarity, quality-based search filtering, hybrid semantic
and metadata ranking, contrastive relevance filtering, and authenticated semantic
result thumbnails. Existing consent, authorization, capture-bound image access,
retention and session isolation remain enforced.

Ranking remains imperfect, including partial physical keyboard relevance.
Stylized bookshelf recall is weak when labels are absent. The local checkpoint's
training-source identity is unverified, and physical evaluation is incomplete.
The contrastive gate is conservative and fixture-evaluated, not a calibrated
confidence probability or a guarantee of relevance on other scenes.

## Validation and scope

Implementation validation: backend148 passed; final focused13 passed;
PostgreSQL37 passed; dashboard135 passed; build/typecheck/whitespace passed.
Existing warnings remain. At implementation time the development database was
empty and the live backend unavailable, so original physical searches could not
be replayed. The physical evidence above was reported subsequently by the operator.
No tests were added or rerun while saving this checkpoint.

The checkpoint commit includes only the appropriate Phase 7F source, evaluator,
existing regression additions, documentation and synthetic evaluation JSON.
Credentials, private images, model files, logs, `.env`, `tmp/` and unrelated
reports are excluded. No new dependencies or models, merge or push.

Changed: hybrid service/ingestion/API, dashboard search/image components,
regressions, evaluator and [measured details](results/phase7f-semantic-relevance.json).

## Restart

Stop backend/dashboard in their owning terminals, then from repository root:

```powershell
$env:PRIVATE_IMAGE_STORAGE_ENABLED="true"
cmd /c scripts\start-viewsense-postgres.cmd
npm.cmd --prefix frontend/dashboard run dev -- --port 5173 --strictPort
```

Use separate terminals; reload/reconnect dashboard. Explicit per-session image
consent remains required. No migration or mobile rebuild.
