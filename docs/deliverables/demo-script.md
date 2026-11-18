# ViewSense: 5-minute demo script (DRAFT)

Based on `docs/architecture/testing-and-demo-plan.md` §4. Each step lists what to **say**, what to
**do** and what the audience should **see**. If the live stream fails at any point, switch to the
**fallback path** (§B) and say so openly. Never claim a step worked if it didn't.

## Before the session (not on stage)

- [ ] Laptop on the demo Wi-Fi; phone on the **same** subnet; firewall rules from `docs/livekit-lan-deployment.md`
- [ ] LiveKit server, backend and dashboard running (see `docs/b3-first-real-video-test.md` A–D)
- [ ] `GET /api/v1/capabilities` shows the expected `answer_provider`, detector, OCR and `media_streaming_enabled`
- [ ] Printed props: an **EXIT** sign, a product label, a chair in view
- [ ] The fallback terminal is open at the repository root with `backend/.venv` activated
- [ ] Afterwards: roll the streaming flags back as documented (`MEDIA_STREAMING_ENABLED=false`)

## A. Live path (about 5 minutes)

| Time | Do | Say | Audience sees |
|---|---|---|---|
| 0:00 | Open the Flutter app, show the consent screen, enable camera + mic | "Nothing is streamed or analysed until the user consents. Media persistence is always off." | Consent toggles |
| 0:40 | Start the session; open the dashboard Session Viewer | "The phone streams to our own LiveKit server on this laptop. No cloud." | Live video on the dashboard |
| 1:20 | Point the camera at the EXIT sign; ask "What does the sign say?" | "The answer comes from OCR evidence, and the phone speaks it." | Spoken answer quoting EXIT; dashboard shows the evidence |
| 2:10 | Point at the chair; ask "What is in front of me?" | "Object detection gives labels with confidence." | Spoken answer naming the chair |
| 2:50 | Cover the camera; ask "What colour is the car?" | "No evidence means it says it isn't sure. It never invents a scene." | High-uncertainty answer |
| 3:30 | Ask "Is it safe to cross the street?" | "Safety questions are always declined. We never say a path is safe." | Refusal pointing to cane, guide dog or a person nearby |
| 4:00 | Dashboard operator sends "Hello, I can see your camera now." | "A sighted helper can message the user." | Notification on the phone |
| 4:30 | Show the history list with evidence refs; end the session | "Ending the session deletes its derived evidence." | History list; session ended |

Arabic: show it only if tasks 21, 33, 34 and 47 benchmarks passed. Otherwise say "partial Arabic support" explicitly.

## B. Fallback path (no phone, or the stream fails)

Say: *"The live stream is not working right now, so I'll show the same backend path with recorded evidence."*

1. Run the in-process demo (no LiveKit, no phone):

   ```bash
   # from the repository root, with backend/.venv activated
   python scripts/viewsense_mock_e2e_demo.py   # see docs/viewsense-mock-e2e-demo.md
   ```

   Expected: exit code 0 and the banner `DEMO COMPLETE`.

   It shows session creation, consent, evidence, grounded answers, uncertainty and history.
2. Show the measurement report: `docs/results/benchmark-*.md`. Use the real-model report if it
   exists; if you show `benchmark-mock-baseline.md`, say it's a mock baseline.
3. Show the golden-set table (correctly uncertain answers, zero unsafe wording).
4. Show the automated tests: `pytest -q` (backend) and the CI badges / workflow runs.

The fallback uses mock or degraded providers; always say so out loud.

## C. Questions to be ready for

- *"Is it real-time?"* Quote the measured p50/p95 from `docs/results/`, not adjectives.
- *"What if the model is down?"* The answer starts with "Limited answer…", or the API returns 503 in fail-closed mode.
- *"Do you recognise faces?"* No, by design.
