# Wave 10 engineering report — First device-to-dashboard integration

| Field | Value |
|-------|--------|
| **Date** | 2026-11-14 |
| **Branch** | `develop` — merged `origin/develop` (PR #4) + restored Waves 7–9 stash |
| **Primary goal** | First **real** phone ↔ backend ↔ dashboard demo |

## Environment evidence (this machine)

| Check | Result | Label |
|-------|--------|-------|
| Flutter SDK | Not on PATH | **BLOCKED** (Task 12 local run) |
| Docker CLI | Present | CONFIG |
| Docker engine | Responding (`docker ps`) | LOCAL |
| Port **8000** | In use by **non-ViewSense** container | **BLOCKER** for default local API probe |
| LiveKit **7880** | `ConnectionRefused` | **BLOCKED** (Task 14) |
| `TEST_DATABASE_URL` | Unset | PG integration **NOT RUN** |
| Physical device test | Not executed | **NOT VERIFIED** |

## Work delivered (implementation)

| Item | Path |
|------|------|
| Integration probe CLI | `scripts/integration_readiness_probe.py` |
| Device↔dashboard runbook | `docs/architecture/device-to-dashboard-integration-procedure.md` |
| Flutter SDK install guide | `docs/architecture/flutter-sdk-install-windows.md` |
| Task 31–32 in-process smoke | `backend/tests/test_device_dashboard_integration_readiness.py` |
| Operator LAN prep tests | `backend/tests/test_operator_real_delivery_offline.py` |
| Subscriber disconnect contract | `LiveStreamPanel.test.ts` |

Task **62** mobile retry/queue code from Wave 9 — **unchanged**.

## Test results

| Command | Result | Kind |
|---------|--------|------|
| `python scripts/integration_readiness_probe.py` | See console (flutter fail, livekit fail) | CONFIG probe |
| `pytest -q` (full backend) | Recorded in integration report | LOCAL |
| `pytest tests/test_device_dashboard_integration_readiness.py tests/test_operator_real_delivery_offline.py -q` | **4 passed** | MOCK-INT |
| `pytest -q` (full) after stash merge + conflict fix | **982 passed**, **50 skipped** | LOCAL |
| `npm test -- --run` (dashboard) | **40 passed** | LOCAL |
| `flutter test` | **NOT RUN** | — |

## Task status (priority items)

| Task | Status |
|------|--------|
| **12** | CONFIG READY — SDK install doc; APK steps; **not device verified** |
| **14** | BLOCKED — no LiveKit listener; image pull not approved |
| **29–30** | CODE + LOCAL tests; **LAN NOT VERIFIED** |
| **31–32** | MOCK-INT round-trip test added; dashboard panels unchanged |
| **51–52** | Offline publish payload tests; real delivery **NOT VERIFIED** |
| **39** W2 gate | **NOT PASSED** (unchanged — no real video) |
| **62** | Offline/fake tests from Wave 9; device T17 **NOT RUN** |

## APK / device decision

**Not ready to claim device-verified integration.** Configuration, probe, and runbook are ready for a team workstation with:

1. Free **8000** (or custom port + dart-define),
2. Flutter SDK,
3. Approved LiveKit compose start,
4. Physical Android on same LAN.

## Next integrated milestone

**M1 — Sequence A (HTTP only) on phone:** session → History Q&A → dashboard HTTP panels same session (no LiveKit).

**M2 — Sequence B:** LiveKit publish + dashboard video (Task 39 gate evidence).

Requires: user approval for LiveKit image pull + resolve port **8000** conflict or alternate backend port.