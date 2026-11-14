# ViewSense — Task 55 Week 3 gate report

| Field | Value |
|-------|--------|
| **Roadmap task** | **55 — Week 3 gate deliverable** |
| **Official definition** | `docs/architecture/development-implementation-plan.md` (Phase 3) |
| **Assessment date** | 2026-11-13 |
| **Gate decision** | **NOT PASSED** — mock orchestration only; no real voice→VLM→Piper→LAN demo |

---

## 1. Official requirement (verbatim)

| Field | Text |
|-------|------|
| **Title** | Week 3 gate deliverable |
| **Description** | **Pending.** E2E: voice question → retrieval → local/LAN VLM → Piper → spoken grounded answer with evidence; dashboard timeline |
| **Expected result** | Per sprint W3 gate (free-stack variant: no hosted HF) |

---

## 2. Decomposed criteria

| # | Criterion | Status | Evidence type |
|---|-----------|--------|---------------|
| W3-1 | Voice capture → STT → question text | **PARTIAL** | `test_week3_gate_mock.py` (FakeStt); real faster-whisper **NOT RUN** |
| W3-2 | Retrieval uses stored frame evidence | **MET (mock)** | `test_week3_gate_mock.py` + `test_week3_vision_evidence_integration.py`: `evidence_refs` resolve to `GET /frames` rows (fresh `sample_pipeline_evidence`) |
| W3-3 | VLM answer grounded (not fabricated) | **PARTIAL** | `VLM_PROVIDER=grounded` in voice fixture; weights **NOT RUN** |
| W3-4 | Piper spoken output | **PARTIAL** | FakeTts WAV in mock test; Piper binary **NOT RUN** |
| W3-5 | Dashboard timeline (frames + history) | **PARTIAL** | API `GET /frames` + `GET /history` in mock test; dashboard UI **NOT LAN** |
| W3-6 | Arabic answer certification | **NOT MET** | Task **54** PARTIAL; `ar` not certified |

---

## 3. Automated evidence (this wave)

| Command | Exit | Result | Kind |
|---------|------|--------|------|
| `pytest tests/test_week3_gate_mock.py -q` | (see integration report) | 1 test | MOCK voice/VLM/TTS |
| `pytest tests/test_voice_questions.py -q` | (regression) | Subset | MOCK |
| Real LAN VLM + Piper E2E | — | **NOT RUN** | Blocked: models, Task **14** |

---

## 4. Blockers to pass

1. Real STT/TTS binaries and benchmarks (Tasks **33**, **34**, **58**).
2. Real local/LAN VLM path (Tasks **42**/**44**, **48**).
3. LiveKit + device demo optional for W3 but required for full product narrative (Task **14**).
4. Flutter E2E UI (Task **50**, SDK not on audit PATH).

**Preserved:** Task **39** remains **NOT PASSED**; Task **14** **BLOCKED** without LAN server.
