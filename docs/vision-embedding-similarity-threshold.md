# Vision embedding similarity — Task 41 threshold and test fixtures

| Field | Value |
|-------|--------|
| **Roadmap** | Task **41** — Image similarity detection in pipeline |
| **Purpose** | Near-duplicate suppression at ingest; semantic “seen before” via Task **40** |
| **Real CLIP** | **NOT VERIFIED** on default CI — OpenCLIP weights require explicit approval |

---

## 1. Production configuration

| Setting | Default | Meaning |
|---------|---------|---------|
| `FRAME_EMBEDDING_DUPLICATE_MAX_DISTANCE` | `0.06` | Max **cosine distance** vs a prior session embedding to treat a new frame as a near-duplicate (ingest `status=duplicate`, issue `near_duplicate`, `stored=false`). |
| `FRAME_EMBEDDING_DEDUP_LOOKBACK` | `20` | Max prior embeddings compared per ingest via `VisualMemory.search_similar` (session-scoped). |

For **L2-normalised** unit vectors, cosine **distance** `d` relates to cosine **similarity** `s` as `d = 1 - s` when both vectors are unit length. Default `d ≤ 0.06` ≈ `s ≥ 0.94`. The helper `cosine_distance()` in code returns **distance**, not similarity.

Implementation: `app/services/vision/embeddings/similarity.py`, `FrameIngestionService._near_duplicate_match`.

### Limitations (honest scope)

| Topic | Limitation |
|-------|------------|
| Threshold calibration | Default `0.06` is a **development default**, not measured on real OpenCLIP ViT-B/32 (or other) checkpoints with your scenes. |
| Unnormalised vectors | `cosine_distance` normalises internally; severely skewed vectors may behave differently than production CLIP outputs. |
| Synthetic PIL tests | `_ColorAxisEmbedder` buckets RGB into 512 axes — **not** CLIP semantics; same bucket ⇒ distance `0` even when pixels differ slightly. |
| Session scope | Near-duplicate never compares across sessions; aligns with consent boundaries. |
| Storage bounded | Near-dup returns `stored=false`; byte-dup skips pipeline re-run; both respect ingest rate limits and concurrency slots. |
| Missing embeddings | If the embed step is `unavailable`/`failed`, **no** `near_duplicate` claim is made. |

---

## 2. Behaviour summary

| Check | When | Outcome |
|-------|------|---------|
| Byte-identical frame | SHA-256 in per-session window | `duplicate` (no re-run) |
| CLIP near-duplicate | After pipeline, embedding present | `duplicate` + `near_duplicate` issue |
| No embedding | `EMBEDDING_PROVIDER=none` or failed embed step | **No** near-duplicate claim; full store path if consent OK |
| Cross-session | Always | **Never** compared |

“Seen before” **questions** use Task **40** semantic retrieval (`relevance_score` ≥ 0.5 in grounded provider), not ingestion heuristics alone.

---

## 3. Documented test vectors (synthetic — not OpenCLIP)

These are used in automated tests only. They do **not** prove real CLIP quality on photographs.

| Fixture | Vectors | Expected `is_near_duplicate` @ 0.06 |
|---------|---------|--------------------------------------|
| `test_cosine_near_duplicate_threshold` | `[1,0]` vs `[0.99,0.01]` (padded to 512 in ingest tests) | **Yes** |
| Same | `[1,0]` vs `[0,1]` | **No** |

### PIL “test images” (HTTP ingest tests)

| Pattern | Embedder (test-only) | Role |
|---------|---------------------|------|
| Solid RGB `(40,90,120)` vs `(41,91,121)` (same bucket) | `_ColorAxisEmbedder` maps coarse RGB → one axis | Near-duplicate ingest |
| `(10,10,10)` vs `(200,5,5)` | Same embedder | Far — both stored |

See `backend/tests/test_image_similarity_ingest.py` (synthetic embedder injection).

### PostgreSQL / axis embedder E2E

`tests/integration/postgresql/test_e2e_semantic_qa_http.py` uses `_AxisTestEmbedder` — **test-only**, not production.

---

## 4. Verification ladder

| Tier | Command / action | Evidence type |
|------|------------------|---------------|
| A | `pytest tests/test_embedding_near_duplicate.py tests/test_image_similarity_ingest.py -q` | Synthetic vectors + mock embedder |
| B | `pytest tests/test_semantic_retrieval.py -q` | Task 40 wiring (related) |
| C | `TEST_DATABASE_URL=… pytest tests/integration/postgresql/test_e2e_semantic_qa_http.py -k near_duplicate` | PostgreSQL + pgvector |
| D | Approved OpenCLIP checkpoint + real scene images | **REAL** — not run by default |

---

## 5. Related files

| Path | Role |
|------|------|
| `app/services/vision/ingestion.py` | Near-duplicate gate |
| `app/services/vlm/grounded_provider.py` | `similar` / “seen before” answers |
| `app/services/questions/question_service.py` | Semantic retrieval anchor |
