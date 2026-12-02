# Phase 8F — opt-in preparation

Implemented scoped four-thread inference inside the shared gate, with restoration
in `finally`; selective English scene routing; exact-preview revalidation;
persisted answer provenance and dashboard status. Stable launcher SHA-256 remains
`cce803d68d273874f82adfa3a16bc540665f0f032901d79a9e4ded815f387244`.
Defaults, grounding, 32-token/six-second bounds and deterministic routes remain.

One fixed real run failed acceptance: zero accepted answers. Four ordinary calls
timed out at 6.062–6.263 seconds. Successful native descriptions were invalidated
after expiry, consent revocation and authorization loss; deletion timed out.
All eight calls restored one thread. Controlled tests cover successful deletion.

Detection/OCR milliseconds, before → concurrent → after:
741/2922 → 6908/2827 → 773/2962. Whole frames: 4.124 → 10.158 → 4.170 seconds.
Warning evaluation: 0.160 ms; this excludes fresh-camera detection and phone output.
One before/after pair shows no persistent slowdown in this sample, not a latency guarantee.
Results: [JSON](results/phase8f-validation.json). No further tuning performed.

Checks passed: 86 focused backend tests; 54 preservation tests (one real test
deselected); 140 dashboard tests and production build. Existing Starlette
deprecation and dashboard bundle-size warnings remain. The real acceptance
test failed its accepted-current-answer assertion; this is not a successful demo.

Physical test, from repository root (existing PostgreSQL/LiveKit and private `.env`):

```powershell
docker start viewsense-postgres-dev
docker compose -f livekit/docker-compose.yml up -d
cmd /d /c scripts\start-viewsense-generative-demo.cmd
```

Separate terminals:

```powershell
cd frontend/dashboard
npm run dev
```

```powershell
cd frontend/mobile_flutter
flutter run --no-pub -d <device> --dart-define=VIEWSENSE_API_BASE_URL=http://<LAN_IP>:8000/api/v1/
```

Verify launcher LiveKit address matches LAN. Start camera; explicitly consent to
image storage; pair dashboard using viewer credential. Ask “Describe this image briefly.”
Then change view, wait 30 seconds, ask “Describe the scene you saw earlier.”
Inspect source/status and exact capture citations. Check Arabic, OCR, counts,
confirmation, room numbers and safety remain deterministic. During generation,
observe detection/OCR and warning sound/vibration; repeat afterward. Revoke storage,
delete an image, then wait 180 seconds: unavailable captures must never generate.
No physical session was executed here.
