# ViewSense mock end-to-end demonstration (Task 68)

| Field | Value |
|-------|--------|
| **Kind** | **Mock / synthetic** — not LAN LiveKit, not real STT/TTS/VLM |
| **Script** | `scripts/viewsense_mock_e2e_demo.py` |
| **Duration** | ~30s in-process (no external services) |

## What this demonstrates

1. Capabilities and answer-language certification (English-only generation by default).
2. Session creation with camera consent and owner bearer token.
3. English Q&A with **high uncertainty** when no evidence exists.
4. Arabic **answer** rejection until `ARABIC_ANSWER_CERTIFIED=true` (Task 54).
5. Synthetic frame evidence injection and **evidence_refs** resolving to `GET /frames`.
6. Session **DELETE** with frame list empty afterward (Task 66 mock path).
7. Cross-session isolation smoke test.

## Setup

- Python 3.11+ with backend dependencies installed (`pip install -r backend/requirements.txt`).
- Repository root as working directory.
- **No** `.env` secrets required (script sets safe development defaults).

## Run

**In-process (default, includes synthetic evidence):**

```bash
python scripts/viewsense_mock_e2e_demo.py
```

**HTTP (running API, skips evidence injection steps):**

```bash
python scripts/viewsense_mock_e2e_demo.py --api-base http://127.0.0.1:8000/api/v1
```

Expected exit code: **0** and banner `DEMO COMPLETE`.

Automated smoke: `pytest backend/tests/test_viewsense_mock_e2e_demo.py -q`

## Cleanup

In-process only — no files or databases created.

## Troubleshooting

| Symptom | Action |
|---------|--------|
| `ModuleNotFoundError: app` | Run from repo root; script adds `backend/` to `PYTHONPATH`. |
| Step 6 empty `evidence_refs` | Ensure `VLM_PROVIDER=grounded` (script default) and fresh evidence fixture timestamps. |
| Arabic step fails unexpectedly | Confirm `ARABIC_ANSWER_CERTIFIED` is not set to `true` without team approval. |

## Full LAN course demo (not covered by this script)

Follow `docs/architecture/testing-and-demo-plan.md` §3 (LiveKit, Flutter, real devices). Task **14** must be **VERIFIED** before claiming live video.
