# ViewSense presentation outline

Use 11 slides for a 10–12 minute talk, followed by the three-minute demo below. Status labels are deliberate: **VERIFIED** means demonstrated by the cited result; **NOT VERIFIED** means it must not be presented as working.

## Slide 1 — ViewSense

- Camera-and-voice assistance for blind and visually impaired users
- Team: [NAME], [NAME], [NAME]
- Course / date: [COURSE], [DATE]

**Speaker notes:** Introduce ViewSense as a local-first multimedia system that turns current and recent camera evidence into concise object and text descriptions.

## Slide 2 — Problem and users

- Users may need quick access to printed text, object names, and recent visual context.
- Cloud-only tools add connectivity, privacy, and recurring-cost constraints.
- Vision models can miss objects or sound more certain than their evidence supports.

**Speaker notes:** Focus on access to information, not autonomous mobility. The design goal is useful evidence with explicit uncertainty.

## Slide 3 — User workflow

1. The user gives camera and streaming consent in the Flutter app.
2. The phone publishes live video to the laptop over the same Wi-Fi.
3. The backend samples frames and creates object, text, and embedding evidence.
4. The dashboard shows the video and session evidence; the app can optionally announce newly detected object names.

**Speaker notes:** Phone-to-dashboard video is **VERIFIED** on real devices. Box overlays and optional announcements are merged but **NOT VERIFIED on a physical device**.

## Slide 4 — Architecture diagram

Draw one left-to-right flow with a feedback branch:

`Flutter phone → LiveKit → frame sampler → ingestion → YOLO11n / PaddleOCR / OpenCLIP → session evidence + PostgreSQL/pgvector → search and grounded answers → dashboard / phone playback`

Add side labels: “session credential”, “shared inference gate”, “about 1 analysed frame/s in the live test”, and “drop frames when busy”. Draw the dashboard as a LiveKit viewer and evidence client, not as a second inference path.

**Speaker notes:** The live path reuses the same providers as offline processing. Credentials and stored evidence are session-scoped. Streaming and model flags remain off by default.

## Slide 5 — Multimedia database and search

- Session-scoped observations connect timestamps, object labels, OCR text, confidence, bounding boxes, and evidence references.
- pgvector stores OpenCLIP embeddings for semantic and image-similarity retrieval.
- Raw camera frames are not retained by the normal pipeline; derived evidence is removed when its session ends.

**Speaker notes:** OpenCLIP was **VERIFIED** offline and was enabled in the live run. Live execution does not by itself verify live search quality.

## Slide 6 — AI models and why

| Need | Model | Reason |
|---|---|---|
| Object detection | YOLO11n ONNX | Small CPU-capable detector with boxes and labels |
| English / Arabic text | PaddleOCR | Local OCR with both language paths |
| Semantic search | OpenCLIP ViT-B/32 | Shared image/text embedding space |
| Grounded answers | SmolVLM-256M plus evidence templates | Local generation with verification and abstention |

**Speaker notes:** Real YOLO11n, PaddleOCR, OpenCLIP, and SmolVLM were benchmarked on CPU. Live YOLO and enabled CLIP are **VERIFIED**; live OCR is **NOT VERIFIED** because OCR was off in that test.

## Slide 7 — What works now

| Capability | Status | Evidence |
|---|---|---|
| Real phone video on dashboard | **VERIFIED** | Live device test, 2026-11-18 |
| YOLO11n on live frames | **VERIFIED** | Detected laptop, person, bottle; about 1 analysed frame/s |
| CLIP embeddings on live path | **VERIFIED ENABLED** | Enabled in the same live test |
| OCR on live frames | **NOT VERIFIED** | OCR was off during the live test |
| Box overlay and optional announcements | **MERGED; DEVICE TEST NOT VERIFIED** | Implementation merged; physical-device check pending |

**Speaker notes:** Keep implementation status separate from physical-device evidence. Mention the 1–2 second box delay before showing the overlay.

## Slide 8 — Measured results

From `docs/results/real-vision-baseline-2026-11-18.md` and `real-vlm-baseline-2026-11-18.md`:

| Offline result | Measurement |
|---|---:|
| YOLO11n p50 / p95 | 55.01 / 58.63 ms |
| PaddleOCR EN / AR CER | 0.0333 / 0.2000 |
| OpenCLIP text→image recall@1 / recall@5 | 0.8333 / 0.8333 |
| OpenCLIP image→image recall@1 / recall@5 | 1.0000 / 1.0000 |
| VLM golden set | 20/20 correct |
| VLM real-vision set | 65/66 correct or correctly uncertain |

**Speaker notes:** These are offline results on small test sets, not estimates of field performance. CER is lower when better. The vision set has 30 synthetic/self-made images.

## Slide 9 — Limitations

- The 30-image vision set is small and synthetic/self-made.
- Arabic OCR was weaker than English: CER 0.2000 versus 0.0333.
- The VLM abstains often: on the 66-item real-vision set, 42 answers came from the evidence gate without a model call; 16 model answers were kept.
- Boxes may lag 1–2 seconds behind video.
- Occasional duplicate or false detections occur, including an observed “person x2”.
- Live OCR and the merged overlays/announcements still need device verification.

**Speaker notes:** These limits define the next tests. Do not generalize the benchmark beyond its fixtures.

## Slide 10 — Ethics and privacy

- Explicit consent before camera streaming or analysis.
- No face recognition.
- Session-scoped credentials and evidence access.
- No normal-path storage of raw camera frames or recordings.
- Uncertainty and abstention when evidence is insufficient.
- Object announcements are optional, off by default, and name detections only.

**Speaker notes:** Explain what data moves through the system and what is retained. Avoid claims beyond the evidence shown.

## Slide 11 — Next work and team roles

- Verify live English and Arabic OCR on real phone frames.
- Test box scaling, delay, announcement playback, and polling lifecycle on physical devices.
- Expand testing with real camera scenes and 3–5 consenting testers.
- Investigate duplicate detections and VLM missed opportunities.

| Role | Owner |
|---|---|
| Mobile and accessibility | [NAME] |
| Backend, LiveKit, and data | [NAME] |
| Vision, search, and evaluation | [NAME] |
| Dashboard, testing, and presentation | [NAME] |

**Speaker notes:** Replace placeholders only after the team confirms ownership. End by inviting questions after the demo.

## Three-minute live demo script

### Before speaking

- Start the local stack from `docs/RUNBOOK-local-demo.md` and keep the phone awake.
- Prepare a laptop and bottle in view; connect the dashboard using the viewer credential.
- Keep this slide and the result tables open as the backup.

### 0:00–0:40 — consent and stream

**Do:** Show the consent screen, start the live stream, and open the dashboard viewer.

**Say:** “The phone is publishing to our self-hosted LiveKit service on this laptop. The dashboard is receiving the real camera video.”

### 0:40–1:35 — live detection

**Do:** Show the laptop and bottle to the camera, then point out the latest object labels and boxes.

**Say:** “YOLO11n analyses about one sampled frame each second. These boxes can trail the video by one to two seconds, and a detection can be wrong or duplicated.”

### 1:35–2:10 — optional announcement

**Do:** If the physical-device check has passed before the presentation, turn on “Announce objects” and wait for a new object name. Otherwise, leave it off and state that device verification is pending.

**Say:** “Announcements are optional, off by default, and only name newly detected objects.”

### 2:10–2:40 — evidence and search

**Do:** Show the latest session evidence and one session-scoped history/search result.

**Say:** “The stored record is derived evidence: labels, confidence, timestamps, boxes, OCR text when enabled, and embeddings.”

### 2:40–3:00 — close honestly

**Do:** End the session.

**Say:** “Live video, YOLO detection, and enabled CLIP were verified on November 18. Live OCR and physical-device overlay and announcement behaviour remain to be verified.”

### Backup if Wi-Fi fails

1. State: “The live connection is unavailable, so I am switching to recorded results; this is not a live run.”
2. Show the architecture slide, the verified-status table on slide 7, and the result table on slide 8.
3. Show screenshots only if the team has approved non-personal demo images; do not play recordings or imply the current stream worked.
4. Continue with limitations and questions. Do not change any verification label.
