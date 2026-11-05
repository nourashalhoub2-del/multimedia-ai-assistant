# VLM Adapter Design (M3-02)

| Field | Value |
|-------|--------|
| **Document version** | `0.1.0` |
| **Status** | Design only — no implementation in this milestone |
| **Owner** | Member 3 (Backend & AI) |
| **Related** | `docs/api-contract.md` v0.1.0, sprint Week 1 (design) / Week 3 (real provider integration) |

This document specifies the **provider-independent vision-language model (VLM) adapter** for grounded question answering. It does **not** choose a production open-weight model; that decision remains a **team approval** item before Week 3 integration.

---

## 1. Purpose of the VLM adapter

The VLM adapter is the boundary between:

- **Upstream:** Question orchestration (FastAPI), session context, and **retrieved evidence** produced by Member 2 (`FrameEvidence` records and/or ranked frames).
- **Downstream:** A **pluggable inference backend** (mock for dev/tests, real provider in Week 3+).

**Goals:**

1. Generate **short, spoken-friendly** `answer_text` in the requested `language` (see API contract §1.4).
2. Ground answers in **supplied evidence only** (OCR lines, object detections, optional frame references — not free-form world knowledge).
3. Always produce **`uncertainty`** metadata aligned with `docs/api-contract.md` §2.6.
4. Produce **`evidence_refs`** (or inputs that map directly to them) for mobile TTS and dashboard display.
5. Keep the FastAPI application **decoupled** from any single vendor, SDK, or model weight path.

**Non-goals (M3-02 design scope):**

- Running or downloading model weights.
- Replacing Member 2’s OpenCV, YOLO, PaddleOCR, or CLIP pipelines.
- Face recognition or navigation safety judgments.

---

## 2. Provider-independent interface

### 2.1 Conceptual component

```
QuestionService  →  VlmAdapter (interface)  →  ConcreteProvider (mock | remote | local)
                         ↑
              EvidenceBundle + QuestionContext
```

The **question service** (Week 2+ implementation) retrieves evidence and builds a **QuestionContext**. The adapter returns a **VlmAnswerDraft** that the service maps to `POST /api/v1/questions` response fields (`answer_text`, `uncertainty`, `evidence_refs`).

### 2.2 Interface responsibilities

| Responsibility | Owner |
|----------------|--------|
| Define input/output types (design names below; Pydantic models in implementation) | Member 3 |
| Select provider from configuration | Member 3 (`factory`) |
| Build prompts / structured context from evidence | Member 3 |
| Enforce grounding and safety copy rules | Member 3 |
| Call inference (HTTP, local runtime, or mock logic) | Concrete provider |
| Timeouts and error translation | Member 3 adapter layer |
| Map provider output → API contract types | Member 3 |

### 2.3 Design-time operation (single entry point)

**Operation:** `generate_answer(context: QuestionContext) -> VlmAnswerDraft`

| Aspect | Specification |
|--------|----------------|
| **Sync vs async** | Implementation should use `async` if providers perform I/O (HTTP); MockProvider may be sync internally. **Final choice TBD** at implementation. |
| **Idempotency** | Same `context` should yield deterministic output for **MockProvider**; real VLMs may vary slightly — tests must account for that in Week 3. |
| **Timeout** | Configurable upper bound (`VLM_TIMEOUT_SECONDS`); on timeout → fallback path (§8). |

### 2.4 QuestionContext (adapter input)

Logical fields — maps to API + contract types:

| Field | Type | Source | Required |
|-------|------|--------|----------|
| `session_id` | UUID string | Request | yes |
| `question_text` | string | `POST /questions` body | yes |
| `language` | string (`en`, `fr`, `ar`) | Request | yes |
| `evidence_frames` | list of **EvidenceFrame** | Retrieval (M2/M3) | yes (may be empty) |
| `retrieval_notes` | string or null | Optional debug | no |

**EvidenceFrame** (adapter-internal view of contract §2.4):

| Field | Type | Notes |
|-------|------|--------|
| `frame_id` | UUID string | |
| `captured_at` | ISO 8601 datetime | |
| `ocr_lines` | list of **OcrLine** | Contract §2.2 |
| `detections` | list of **ObjectDetection** | Contract §2.3 |
| `relevance_score` | float 0–1 | From retrieval when available |
| `image_reference` | opaque handle or null | Optional pointer for real VLM (path/URL/blob). **Must not** be exposed to clients. Real provider may use 0–N images; **max frames/images TBD** at implementation (sprint: keep small for latency/RAM). |

Member 2 remains authoritative for producing **`FrameEvidence`**; the adapter **consumes** that shape (or a subset) and must not redefine bbox or detection semantics.

### 2.5 VlmAnswerDraft (adapter output)

Maps to question response fields before HTTP wrapping:

| Field | Type | Maps to API |
|-------|------|-------------|
| `answer_text` | string | `answer_text` |
| `language` | string | `language` (echo or normalized) |
| `uncertainty` | **Uncertainty** | Contract §2.6 |
| `evidence_refs` | list of **EvidenceRef** | Contract §2.5 |
| `provider_name` | string | Internal/logging only (not required in API response) |
| `used_fallback` | boolean | Internal/logging; may inform `reason_code` |

---

## 3. MockProvider behavior

**Purpose:** Enable Week 2 integration (questions pipeline, mobile/dashboard) **without** GPU, network inference, or model weights on Member 3’s development machine.

### 3.1 Activation

- `VLM_PROVIDER=mock` (default in development — see §6).
- Factory returns MockProvider when configured.

### 3.2 Deterministic rules (no ML)

MockProvider implements **rule-based** answers from `QuestionContext` only:

1. **Empty evidence** (`evidence_frames` empty or all frames have empty `ocr_lines` and `detections`):
   - `answer_text`: honest “not sure” template in requested language (English templates below; `fr`/`ar` templates **TBD** with Member 1 until second language is chosen).
   - `uncertainty.level`: `high`
   - `uncertainty.reason_code`: `no_matching_evidence`
   - `evidence_refs`: `[]`

2. **OCR keyword match** (case-insensitive substring in `question_text` matching any `ocr_lines[].text`, or generic “sign” / “read” / “text” intents):
   - Select best frame: highest max(`ocr_lines[].confidence`) or highest `relevance_score`.
   - `answer_text`: template citing top OCR snippet(s), e.g. “The sign appears to say {text}, based on recent camera evidence.”
   - `uncertainty.level`: `low` if best OCR confidence ≥ **threshold** (proposed `0.75` for mock; **tunable via env** `MOCK_OCR_CONFIDENCE_THRESHOLD`).
   - `uncertainty.level`: `medium` if below threshold.
   - Populate `evidence_refs` with that frame’s `frame_id`, `captured_at`, `ocr_snippets`, `detection_labels`.

3. **Object/detection match** (question mentions a label present in `detections[].label`, or generic “what is in front”):
   - Select frame with matching label (highest detection confidence).
   - `answer_text`: “I see a {label} in recent camera evidence.” (no spatial safety claims).
   - Uncertainty from detection confidence (same threshold pattern as OCR, proposed `0.6` for detections — **TBD** at implementation).

4. **Conflicting or weak signals** (multiple low-confidence lines):
   - Prefer `medium` or `high` uncertainty and shorter answer.

5. **Safety copy filter** (always):
   - MockProvider must **not** emit phrases implying safe navigation (e.g. “safe to walk”, “clear path”). Align with AGENTS.md and API contract §1.1.

### 3.3 Mock limitations (explicit)

- MockProvider **does not** prove real VLM accuracy.
- MockProvider **does not** perform true visual reasoning; it only patterns on OCR/detection text.
- Multilingual output for `fr`/`ar` in mock mode: **TBD** — options are (a) English-only mock until Week 3, or (b) fixed template tables per language. Team workshop decision required.

---

## 4. Expected inputs (summary)

| Input | Description |
|-------|-------------|
| **User question** | `question_text` from API |
| **Language** | BCP 47-style code per contract (`en`, `fr`, `ar`) |
| **Frame evidence** | Zero or more frames with `frame_id`, `captured_at`, `ocr_lines`, `detections` |
| **OCR** | `OcrLine`: `text`, `confidence`, `bbox` (normalized), optional `language` |
| **Object detections** | `ObjectDetection`: `label`, `confidence`, `bbox` |
| **Optional images** | Only for non-mock providers in Week 3; handle via internal `image_reference` |

Retrieval (which frames to include) is **not** the adapter’s job; the **question service** passes the bundle.

---

## 5. Expected outputs (summary)

Aligned with `POST /api/v1/questions` response (contract §4.2):

| Output | Contract type | Always required |
|--------|---------------|-----------------|
| **Answer** | `answer_text` | yes |
| **Uncertainty** | `uncertainty` (`level`, `message`, optional `reason_code`) | yes |
| **Evidence references** | `evidence_refs[]` | yes (may be empty) |

The HTTP layer adds `answer_id`, `session_id`, `question_text`, `created_at`.

---

## 6. Configuration and environment variables

Documented in `.env.example` when implemented. Design defaults:

| Variable | Purpose | Default (proposed) |
|----------|---------|---------------------|
| `VLM_PROVIDER` | Provider key: `mock`, future `hf`, `ollama`, etc. | `mock` |
| `VLM_TIMEOUT_SECONDS` | Max wait for provider | `30` |
| `MOCK_OCR_CONFIDENCE_THRESHOLD` | Mock low/medium boundary | `0.75` |
| `MOCK_DETECTION_CONFIDENCE_THRESHOLD` | Mock detection boundary | `0.60` |
| `VLM_MAX_EVIDENCE_FRAMES` | Cap frames passed to real VLM | **TBD** (propose `3`) |
| `HF_MODEL_ID` | Hugging Face model id | **TBD** — team model selection |
| `HF_API_TOKEN` | HF inference auth | secret, never commit |
| `OLLAMA_BASE_URL` | OpenAI-compatible local server | **TBD** — teammate GPU host |

**Week 1 / Week 2 development:** only `VLM_PROVIDER=mock` is required.

---

## 7. Grounding rules

All providers (mock and real) must follow:

1. **Evidence-only:** Answer content must be justifiable from `evidence_frames` (OCR text, detection labels, and optionally images shown to the VLM). No inventing objects, text, or colors not supported by evidence.
2. **Uncertainty when insufficient:** If evidence is empty, low confidence, or ambiguous → `uncertainty.level` is `medium` or `high` and `answer_text` must state doubt (contract examples §4.2).
3. **No safety navigation claims:** Never state or imply the environment is safe to navigate.
4. **No face recognition:** Do not identify people; ignore or exclude person-specific prompts if detections include person class — handling of `person` label in YOLO output **TBD** with Member 2 (filter vs ignore).
5. **Cite evidence:** Non-empty answers should populate `evidence_refs` with the frame(s) used.
6. **Prompt structure (real VLM, Week 3):** System/developer instructions will embed serialized OCR/detections and require the model to refuse when evidence is missing. Exact prompt text **TBD** at implementation after model choice.

---

## 8. Fallback behavior when a real provider is unavailable

**Precondition:** `VLM_PROVIDER` is not `mock` (e.g. `hf`, `ollama`).

| Condition | Behavior (design) |
|-----------|-------------------|
| Provider timeout | Retry policy **TBD** (propose: no retry, single attempt). Then fallback. |
| Provider HTTP/network error | Fallback |
| Provider returns empty/invalid response | Fallback |
| Missing API token / misconfiguration | Log error; fallback in dev; **503 vs degraded 200 TBD** per contract §4.2 note |

**Fallback chain (proposed order):**

1. **Evidence-only composer** (deterministic, similar to MockProvider rules) — returns 200 with high uncertainty if needed.
2. If composition impossible → return **503** `service_unavailable` **OR** 200 with high uncertainty only — **team TBD** (contract §6 “Degraded answer when VLM down”).

**Important:** Fallback must be labeled internally (`used_fallback=true`) for metrics and demo honesty.

MockProvider is the **default** so development never depends on external inference.

---

## 9. Testing strategy

### 9.1 Unit tests (MockProvider — Week 2 implementation)

| Case | Expected |
|------|----------|
| Empty evidence | High uncertainty, empty `evidence_refs` |
| Single high-confidence OCR “EXIT” + question “what did the sign say” | Low uncertainty, ref contains “EXIT” |
| Detections include `door`, question “what is in front” | Answer mentions door, appropriate ref |
| Low OCR confidence | Medium uncertainty |
| Question with no match | High uncertainty |

Tests use **fixed** `QuestionContext` fixtures (no network, no files).

### 9.2 Contract alignment tests

- Map `VlmAnswerDraft` fields to JSON shapes in `docs/api-contract.md` §2.5, §2.6, §4.2 (schema validation in implementation).

### 9.3 Integration tests (Week 3+)

- `POST /api/v1/questions` with mock provider and fake evidence store.
- Optional: recorded golden outputs for demo scripts (**not** claimed as model benchmarks).

### 9.4 What mock tests do **not** prove

- Real VLM quality, multilingual fluency, or OCR replacement.
- GPU/hosted inference latency (measure separately in M3-07).

---

## 10. Future integration (Week 3 and later)

Per sprint plan:

| Milestone | Work |
|-----------|------|
| **Week 3** | Implement `factory`, `MockProvider`, and **one** real provider behind team-approved model + runtime (e.g. HF serverless or Ollama on teammate machine). Wire into question service after M2 retrieval (M2-09). |
| **Week 3** | Multilingual answers (M3-05) — verify `fr` or `ar` with chosen model; until then mock may use English templates only (**TBD**). |
| **Week 4** | End-to-end metrics (M3-07): latency, error rate, uncertainty rates; document **measured** results. |
| **Later** | Additional providers via same interface; optional image bytes to VLM within `VLM_MAX_EVIDENCE_FRAMES`. |

### 10.1 Planned module layout (implementation reference — not created in M3-02 design)

```
backend/app/services/vlm/
  base.py          # protocol / ABC
  mock_provider.py
  factory.py
  prompts.py       # Week 3+
  hf_provider.py   # Week 3+, if approved
  ollama_provider.py  # Week 3+, if approved
backend/app/schemas/evidence.py  # mirror contract types
backend/tests/test_vlm_mock.py
```

### 10.2 Dependencies on other members

| Dependency | Member | Needed for |
|------------|--------|------------|
| `FrameEvidence` JSON from pipeline | 2 | Realistic mock/integration tests |
| Retrieval ranking / `relevance_score` | 2 | Better frame selection |
| STT/TTS language support | 1 | End-user language choice |
| Approved VLM model + hosting | All | Real provider Week 3 |

---

## 11. Open decisions (do not assume)

Tracked in `docs/api-contract.md` §6 plus:

| Topic | Status |
|-------|--------|
| Production VLM model and license | **TBD** — team approval before real provider code |
| Degraded 200 vs 503 when VLM down | **TBD** |
| Mock `fr`/`ar` templates | **TBD** until second language chosen |
| Max images/frames sent to real VLM | **TBD** (proposed cap documented above) |
| Person class in detections | **TBD** with Member 2 |

---

## 12. Changelog

| Version | Date | Changes |
|---------|------|---------|
| 0.1.0 | 2026-11-05 | Initial M3-02 design: interface, MockProvider rules, config, grounding, fallback, testing, Week 3 notes. |
