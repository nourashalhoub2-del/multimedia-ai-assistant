# Testing and Demonstration Plan

**Scope:** Free local/LAN stack; preserve 43 existing backend tests.

---

## 1. Test categories

| ID | Area | Method | Pass criteria |
|----|------|--------|---------------|
| T01 | Real-time object detection | Vision worker unit + sample video | Door/chair label in JSON |
| T02 | English OCR | PaddleOCR fixture image | Text "EXIT" conf ≥ threshold |
| T03 | Arabic OCR | AR test image | Arabic chars in `ocr_lines` |
| T04 | Image Understanding (5) | VLM integration | Grounded answer OR high `uncertainty` — never fabricated detail |
| T05 | Image similarity | CLIP cosine | Duplicates flagged |
| T06 | Semantic search | pgvector query | Query "sign" returns frame with EXIT |
| T07 | EN speech recognition | faster-whisper wav | WER < TBD on sample |
| T08 | AR speech recognition | AR sample audio | WER logged; **required before Arabic Voice Interaction (17) claim** |
| T09 | EN TTS | Piper | Playable WAV |
| T10 | AR TTS | Piper AR voice | Voice file + license verified; listening checklist pass |
| T11 | Spoken Q→A | E2E mobile or script | Hear answer < TBD s |
| T12 | Historical visual Q | POST after delay | Uses older frame_id |
| T13 | Phone→desktop stream | LiveKit manual | Video visible dashboard |
| T14 | Desktop→phone message | Data/RPC | Payload received on phone |
| T15 | Session isolation | Two sessions + wrong API token | No cross frames; 401/403 without session token |
| T16 | Permissions | LiveKit grants | `operator`: data yes; **cannot** publish camera/mic; viewer read-only |
| T17 | Reconnection (LAN) | Kill Wi-Fi 5s on same subnet | Auto-rejoin or clear error; document remote separately |
| T18 | CPU/memory | Log RSS during pipeline | No OOM on 8 GB |
| T19 | E2E latency | Timestamp stages | Document p50/p95 honest |

---

## 2. Automated suites (CI)

| Suite | Runs on |
|-------|---------|
| `backend/tests/*` (43+) | Every commit — **mock VLM** |
| Vision worker `pytest` | CPU — small fixtures |
| Flutter `flutter test` | Widget/unit |
| Dashboard `vitest` | API mocks |

**No CI dependency on GPU or full VLMs** — use markers `@pytest.mark.gpu`.

---

## 3. Mock API demo script (no LiveKit)

| Artifact | Purpose |
|----------|---------|
| `scripts/viewsense_mock_e2e_demo.py` | Task **68** in-process mock walkthrough |
| `docs/viewsense-mock-e2e-demo.md` | Setup, run, troubleshooting |

## 4. Manual LAN demo script (≈5 minutes)

1. Start PostgreSQL, LiveKit OSS, FastAPI on LAN laptop.  
2. Open Flutter app — consent — join session.  
3. Dashboard operator joins — live video visible.  
4. Point camera at EN sign — wait for OCR preview on dashboard.  
5. Ask in English: “What does the sign say?” — hear Piper answer.  
6. Show uncertainty: cover camera — ask color of car — high uncertainty spoken.  
7. Operator sends “Please move slightly left” via data message — phone shows notification.  
8. Optional AR: only if tasks **21, 33, 34, 47** benchmarks passed; otherwise state partial Arabic support.  
9. Show history list with `evidence_refs`.

---

## 5. Safety/privacy tests

| Test | Expect |
|------|--------|
| Safety wording filter | No “safe to walk” in API answers (mock + VLM prompts) |
| Face | No face ID endpoints |
| Secrets | `git grep` no API keys |
| Retention | Delete session removes frames (task **66**) |
| Internal ingest | `POST /frames/process` without credential → 401 |
| Consent | No persist/stream before consent flag (task **15**) |

---

## 6. Regression

- Keep **MockVlmProvider** tests always green.  
- Contract JSON schema tests against `docs/api-contract.md`.  
- LiveKit token 503 when env empty (existing test).

---

## 7. Changelog

| Version | Date |
|---------|------|
| 0.1.0 | 2026-11-09 |
| 0.3.0 | 2026-11-09 | Auth, operator grants, uncertainty, Arabic gate, LAN reconnect scope |
