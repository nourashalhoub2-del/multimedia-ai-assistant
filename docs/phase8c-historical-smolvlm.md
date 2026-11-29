# Phase 8C — bounded historical JPEG generation

Generation is **off by default**, and `scripts/start-viewsense-postgres.cmd`
explicitly keeps `VLM_PROVIDER=grounded` and
`SMOL_VLM_HISTORICAL_SCENES_ENABLED=false`. No running backend was activated.

## Behavior and changed files

- `backend/app/services/vlm/historical_scene.py`: narrow English historical
  scene-description route, one retained JPEG, conservative verification, final
  access/snapshot revalidation and grounded fallback. Example:
  “Describe the scene you saw earlier.” Optional “in the last 2 minutes” bounds
  the search; this is a latest earlier image description, not a timeline summary.
- `backend/app/services/questions/question_service.py`: query one latest stored
  image older than the 15-second current window and inside the requested window
  and 180-second retention. Other history, object, OCR, room-number, counting,
  Arabic, safety and semantic-search routes keep their existing behavior.
- `backend/app/services/storage/private_images.py`: extend the existing read
  policy to return an exact JPEG/evidence/consent snapshot. Require session ID,
  observation ID and capture timestamp to agree. No schema or storage-policy
  changes; only existing anonymized JPEGs are decoded, in memory.
- `backend/app/api/deps.py`: request-scoped owner credential reauthentication
  before pixel use and after inference, including fallback paths. Legacy access
  cannot obtain this image-generation capability.
- `backend/app/services/vlm/smol_vlm_provider.py` and question diagnostics:
  share the existing request slot, loading and FIFO inference gate. Explicit
  `generation_outcome`, `generation_rejection`, `answer_source` distinguish raw
  accepted generation, deterministically formatted generation, rejected output
  and templates. Diagnostics contain no question, answer, OCR text or pixels.
- Settings, `.env.example`, stable launcher, new unit/PostgreSQL tests, this
  report and the JSON measurement artifact complete the change.

The model receives decoded JPEG pixels plus same-capture metadata meeting the
existing 0.70 confidence policy. Description text remains generated; only an
“Earlier image (N seconds ago)” prefix is added. Unsupported objects, relations,
attributes, counts, incomplete text, uncertain answers and wrong-language text
are rejected. This conservative description vocabulary can reject correct prose.

Revalidation checks credential validity, active session, camera/image-storage
consent, consent version, retention, deletion tombstones, exact metadata and
unchanged JPEG bytes. Connections/transactions close before model inference;
no raw image cache or new persistence is introduced. Fallback metadata is fetched
again before citations are built. The 32-token / six-second cooperative deadline
and bounded gate wait remain unchanged. Native CPU operations can exceed the
deadline; loading/SQL add time outside it. In-flight compute cannot be recalled
on revocation, but its result is withheld.

## Validation and limitations

Focused regression: **689 passed, 2 failed**. Both failures reproduce on isolated
stable `31f7686`: `test_generation_timeout_returns_explicit_uncertainty` expects
12 seconds although the existing cap is six; the Arabic unsupported-language
API test expects English “not certified” although the existing message is Arabic.
No unrelated test or application behavior was changed to satisfy these assertions.
Final targeted unit/safeguard run: **56 passed**. Final PostgreSQL run:
**43 passed, 1 skipped** (the real-model opt-in); separately, the real-model
PostgreSQL pixel-transport/fallback test **passed once for the final prompt**.
The existing Starlette/AnyIO deprecation warning remains.

Real PostgreSQL image/authorization tests use uniquely owned synthetic sessions
and apply existing additive migrations only; they never use the legacy
`pg_conn`/`pg_sql` truncation fixtures. Tests cover exact timestamp and session
binding, latest-image selection beyond a recent-page burst, missing JPEG,
default-off behavior, unauthorized/viewer credentials, consent revoke/regrant,
deletion, same-ID refresh/enrichment, expiration, session end and credential
revocation during inference. Unit tests also verify accepted raw prose,
rejection, privacy-safe attribution, loading invalidation and shared request slot.

Actual offline validation uses existing office/laptop synthetic fixtures,
the existing anonymizer, real PostgreSQL retained JPEGs and the existing model.
Final measured model load: **9.741 s**; calls: **6.645 s / 6.482 s**; isolated test
process peak working set: **1858.85 MiB**. Both calls received 32 tokens / six
seconds, generated only `In` before cooperative timeout, and returned high
uncertainty grounded templates. **Zero accepted real generations in this run.**
Passing this integration test proves real pixel transport and fail-closed behavior,
not answer quality. The accepted-generation branch is covered with controlled
model output, not claimed as a real-model success. Combined backend RAM,
phone/WebRTC performance and usable historical scene acceptance remain unverified.
Arabic generation and spatial reasoning remain excluded. Keep opt-in disabled.
Raw generated outputs and final decisions are separate in
`results/phase8c-historical-smolvlm-2026-11-29.json`.

## Restart

For the stable backend, stop its owning terminal with Ctrl+C, keep LiveKit and
the existing PostgreSQL service running, then execute from the repository root:

```powershell
& .\scripts\start-viewsense-postgres.cmd
```

This stays grounded even if the new flag was exported in the parent shell.
No migration or dependency installation is needed.

For a deliberate local experiment, make a temporary copy of that launcher and
change **only** its relative `cd` to the absolute existing backend directory,
`VLM_PROVIDER` to `local_smol`, and the historical flag to `true`. Add these
existing-model/offline settings; keep every other launcher setting:

```bat
set "SMOL_VLM_MODEL_PATH=C:\viewsense-models\smolvlm-256m-instruct"
set "SMOL_VLM_MAX_NEW_TOKENS=32"
set "VLM_TIMEOUT_SECONDS=6"
set "TRANSFORMERS_OFFLINE=1"
set "HF_HUB_DISABLE_TELEMETRY=1"
set "PRIVATE_IMAGE_STORAGE_ENABLED=true"
```

Run that copy only after stopping the backend in its owning terminal. A session
also needs explicit camera and image-storage consent; a retained JPEG cannot
be reconstructed after expiration or from an earlier non-consenting capture.
Rollback: Ctrl+C, then run the unchanged stable launcher command above.

Reproduce real tests using the existing interpreter, the existing safeguarded
`.env.phase7b-test` credentials loaded without printing them, and the existing
PostgreSQL host/fingerprint gate. Select only
`tests/integration/postgresql/test_historical_smolvlm.py` and
`test_private_image_storage.py`, with a fresh workspace `--basetemp`.
Set `VIEWSENSE_REAL_SMOL_VLM=1`, `HF_HUB_OFFLINE=1`,
`TRANSFORMERS_OFFLINE=1`, and `SMOL_VLM_MODEL_PATH` to the existing model to run
the opt-in real-model test. Optional `VIEWSENSE_PHASE8C_RESULT` writes its
synthetic-only JSON measurements to an explicit output path.
