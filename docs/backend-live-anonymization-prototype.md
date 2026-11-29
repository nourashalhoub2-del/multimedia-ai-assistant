# Phase 7D.4C.1: EXPERIMENTAL — NOT ACCEPTED FOR NORMAL USE

Disabled by default. Branch `feature/backend-live-anonymization`, base `47aa95e`.
Validated QR changes copied from `c2521d8`; no experimental Android processor merged.
No normal-use acceptance, new models or dependencies. Saved as an explicitly
requested experimental checkpoint; no merge or push.

## Architecture

The consenting phone publishes stable original video to its session's `-raw`
room. Only the owner publisher and authorized analysis worker receive grants for
that room. Dashboard viewer/operator grants are limited to the separate `-view`
room. The worker publishes `viewsense-anonymized` as `privacy-worker` there.
Existing original-frame analysis stays transient; existing privacy image storage,
retention, OCR, warnings, Q&A and bilingual providers remain in place.
The unchecked informed-consent option identifies this architecture explicitly.

Full-resolution RGB frames pass through the existing OpenCV face cascades.
Same-frame rectangles receive 40% padding and strong rectangular pixelation/blur.
There is one latest frame and one killable detector child. No faces, late work,
invalid input or relay failure produce opaque/offline output, never an original
fallback. Published dimensions, 12 FPS target and 1.5 Mbps remain unchanged.
The strict experimental APK rejects a token outside a `-raw` room and requires
the private backend capability; ordinary builds default to the stable pipeline.

## Physical result: failed performance gate

Samsung A32 capture was smooth, and original-frame object detection and warnings
worked (user confirmed). Dashboard stayed black. At the stop snapshot:

| Measurement | Result |
| --- | --- |
| Protected frames / FPS | 0 / 0 |
| Opaque frames / source output FPS | 2,036 / 9.02 |
| Detector RPC attempts | 87 |
| Rejected RPCs / completed no-face results | 72 / 15 |
| Stale / latest-frame replacements | 10 / 119 |
| Mean frame processing including conversion/IPC and failed RPCs | 270.79 ms |
| Initializing frame events | 1,757 |

The 180 ms frame budget was not met reliably. Rejected work repeatedly kills
and reinitializes the child, suppressing useful throughput. `worker_rejected`
combines timeout/IPC/error outcomes; these measurements do not distinguish every
rejection's cause or establish pure detector inference latency. No completed
result detected a face. Coverage therefore has NOT been established.

The 75-second resource sampler obtained 19 samples: system CPU mean 16.42%, peak
100%; minimum available RAM 1,566.8 MiB; maximum API plus direct-child working
sets 2,262.8 MiB. These are sampled system/process values, not CPU attribution.
Full concurrent voice Q&A and sustained usable-video trials were stopped at the
performance gate. No conclusion that a different implementation cannot work.

Black output is explained by zero approved frames in the relay. The code publishes
an opaque track before detector readiness. Actual dashboard decoding/subscription
was not instrumented during this trial; a second subscription defect cannot be
excluded. Do not claim live-person coverage or end-to-end delivery acceptance.

## Scoped cleanup and mobile lifecycle investigation

The isolated relay log identifies session
`31fc180d-d19f-474b-987f-5527274ebf2e`, with both exact rooms disconnecting at
14:34:47 local time on 2026-11-29. A subsequent authenticated LiveKit room
inventory found neither `assist-31fc180d-d19f-474b-987f-5527274ebf2e-raw` nor
`assist-31fc180d-d19f-474b-987f-5527274ebf2e-view`. No deletion was necessary.
The validated launcher uses the memory registry; its session state disappeared
on process termination. PostgreSQL trial-window queries returned no candidates.
The safe metadata record is `results/phase7d4c1-session-scope.json`.

Automatic approval review rejected an earlier proposed broad private-room cleanup
because unrelated sessions could be affected. That operation did not execute;
no broad deletion was retried. Only this trial's exact room names were checked.

The failed private API on port 18000 and its USB reverse tunnel were deliberately
stopped. This strict APK cannot enable streaming without that API's capability.
`CameraScreen` fetches capabilities only at initialization; after a controlled
API restart reopen the camera screen/app to refresh. Stop closes the owner session
and publisher. Same-process repeated-session recovery remains unvalidated.
Process termination cleared its transient RAM; graceful shutdown/cache cleanup
was not conclusively measured. Do not weaken privacy to restore the toggle.

An earlier attempt found the ordinary API serving the prototype port's intended
role with the prototype disabled; its isolation was not established and those
measurements were discarded. The final trial used a dedicated port plus a strict
APK. This historical attempt is not evidence of safe original-track isolation.

## Validation

Prototype-focused Python tests: 15 passed (geometry, two synthetic face boxes,
rotation, original bytes unchanged, no-face/failure shielding, hung child kill
and new-child readiness, grants/consent and cleanup attempts). Real LiveKit room
isolation test: 1 passed, including rejection of a tampered viewer JWT. It does
not establish physical face coverage or successful protected viewer delivery.
Broader backend checks: 106 passed; another group had 113 passed and one existing
route-matrix coverage failure for stable stored-image routes. Dashboard: TypeScript
check and 133 tests passed. Flutter: 33 relevant tests plus strict-transport tests
passed; offline APK build passed. No new physical acceptance followed failure.

## Explicit experimental restart only

Run from the repository root in PowerShell, with existing validated local services:

```powershell
powershell.exe -NoProfile -File scripts/run_backend_live_privacy.ps1 -EnablePrototype -Port 18000
& 'D:\dev\Android-SDK\platform-tools\adb.exe' reverse tcp:18000 tcp:18000
```

Reopen the installed strict APK, verify private capability and informed consent,
and create a new session; old memory-registry credentials are invalid. Do not use
this restart for ordinary operation or claim the prototype is accepted.
The read-only scoped audit command (no media or credentials printed) is:

```powershell
powershell.exe -NoProfile -File scripts/run_backend_live_privacy.ps1 -RegistryAudit
```

Smallest next experiment: separately time conversion, IPC, inference and startup,
and test synthetic protected-track reception without exposing original media.
Any scheduling change must retain same-frame processing, a bounded lifecycle and
fail-closed output. Live frontal/profile/moving/distant/multiple-face coverage,
concurrent Q&A and sustained recovery are still required before acceptance.
