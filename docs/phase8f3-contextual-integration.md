# Phase 8F.3 contextual integration

Implemented on `feature/generative-vlm-integration`; real-model acceptance is
**not achieved**. Existing local weights, dependencies, detector thresholds,
four-thread scopes, 32-token cap and six-second native deadline remain intact.
The stable launcher SHA-256 is still
`cce803d68d273874f82adfa3a16bc540665f0f032901d79a9e4ded815f387244`.

## Changes

- `backend/app/services/questions/question_service.py`: scene intent replaces
  phrase-dependent routing for local SmolVLM. All non-scene/protected intents
  stay deterministic regardless of the selective-scene flag. Historical image
  retrieval considers up to the existing five-match retrieval budget.
- `backend/app/services/vlm/smol_vlm_provider.py`: choose the newest clear,
  completed, >=0.70-grounded capture with enough remaining freshness budget and
  matching session/frame/capture/evidence/dimensions/RGB. Respect scene-change
  invalidation. Revalidate before returning. Preserve verified English scene
  wording; retain legacy formatting for other direct provider consumers.
- `backend/app/services/vlm/historical_scene.py`: try later question-relevant
  retained candidates after unsuitable/missing/mismatched/corrupt candidates.
  Each is authorized; captures must be older than 15 seconds and younger than
  180 seconds. Run at most one model call. Consent, snapshot identity, deletion,
  expiry and authorization are checked again around generation. No persistent
  pixel cache, new retention mechanism, or ungrounded retry after generation.
- `backend/app/services/vlm/contextual_grounding.py`: fully parse each generated
  description. Reliable unique object labels, disjoint image-box left/right or
  above/below relationships, and existing conservative adjacency are supported.
  Relations require explicit image scope. OpenCV HSV verification samples the
  inner 50% of each object box, rejects tiny/overlapping/ambiguous regions, and
  requires >=90% agreement in each quadrant with gaps at colour boundaries.
  This estimates object-region colour; it is not segmentation or proof of an
  object's intrinsic colour. Unsupported material, action, count, depth, scene,
  identity, navigation or safety claims fall back. Existing verifier runs first.
- `backend/app/services/vlm/smol_vlm_runtime.py`: pass request-local verified
  visual facts into the existing model prompt; no new models or inference knobs.
- `backend/app/api/deps.py`, `backend/app/api/v1/capabilities.py`: inspect the
  existing singleton without loading it. Add `vision_language_model` with
  `not_loaded/loading/ready/unavailable` and sanitized reason, plus
  `generation_worker_busy`. Ready means model loaded, not quality certified.
- `frontend/dashboard/src/api/client.ts` and `components/SessionViewer.tsx`:
  expose actual readiness and worker occupancy. Existing Q&A route display also
  shows precise runtime subreasons persisted through API and history.
- Focused tests in `backend/tests/test_phase8f3.py`, updated phase8f/phase8f1 and
  provider/grounding expectations, and a real PostgreSQL later-candidate test.
- `scripts/validate_phase8f3.py`: reproducible real offline comparison using
  existing public fixtures and actual YOLO/SmolVLM; no private image or DB writes.

Arabic, OCR, counting, object confirmation, room numbers and warnings retain
deterministic answers. Thresholds and existing privacy/anonymization policies
were not relaxed. No dependency/launcher/performance tuning, commits or pushes.

## Real-model measurement

Final fixed run: three public fixtures (`office_clean`, `laptop_clean`,
`bottle_cup_clean`), each on current and historical paths. Actual YOLO supplies
labels/confidences; actual SmolVLM produces the text. Historical snapshots are
anonymized in memory with a virtual 30-second clock; SQL authorization/privacy
is verified separately. This is not a physical Samsung or concurrent STT/OCR test.

**0/6 accepted; 0/6 added contextual descriptions.** Two calls timed out; four
were rejected for unsupported depth/description claims, ungrounded objects, or
weak object citations. All six restored one thread. An incomplete office answer
began with a correctly grounded chair/door relationship but exceeded the deadline;
it was not salvaged or counted as success. This result does not demonstrate useful
additional visual understanding under the retained constraints.

Exact generated text, baseline templates, decisions, timing and limits:
[measurement JSON](results/phase8f3-contextual-generation.json). The script records
native text even after timeout strictly for these public offline fixtures; runtime
request diagnostics never include questions, answers, pixels or visual facts.

## Verification and remaining issues

Final focused suite: **220 passed**. PostgreSQL privacy/selection suite:
**51 passed, one real-model test deselected** (the separate script ran the real
model). Dashboard: **141 passed**, production build passed. Broader backend run:
**522 passed, two existing wording assertion mismatches**:

- `test_questions_api.py::test_post_question_unsupported_language_mock_returns_422[ar-not certified]`
  expects English text inside the existing Arabic error message.
- `test_grounding_find_quality.py::test_history_filtered_by_target` expects an
  inventory phrase, while the existing provider emits a targeted confirmation.

Both returned phrases are present in `HEAD`; these unrelated modules/assertions
were not changed. Existing Starlette/torch deprecation and dashboard bundle-size
warnings remain. The earlier Samsung `vlm_unavailable` event cannot be recovered;
new requests now retain the runtime subreason instead of only the broad fallback.

## Restart and physical verification

Stop the existing backend with Ctrl+C in its terminal. From repository root:

```powershell
Set-Location C:\Users\HP\Desktop\multimedia-ai-assistant
cmd /d /c scripts\start-viewsense-generative-demo.cmd
```

Keep existing PostgreSQL and LiveKit running. In another root terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/capabilities |
  Select-Object answer_provider,vision_language_model,generation_worker_busy,generative_scene_config
npm --prefix frontend/dashboard run dev
```

Create a new Samsung session, enable camera and explicitly consent to image
storage before capturing; pair the dashboard. No mobile rebuild is required.
Repeat the reported current phrases, then ask for an earlier scene after 30
seconds. Inspect exact citations and generation outcome, not provider selection
alone. Revoke storage/delete/expire images to verify unavailable images cannot
generate. Existing 180-second retention remains; old denied captures are not restored.

Offline measurement (optional, existing environment only):

```powershell
& C:\viewsense-models\backend-demo312\Scripts\python.exe -B scripts/validate_phase8f3.py
```
