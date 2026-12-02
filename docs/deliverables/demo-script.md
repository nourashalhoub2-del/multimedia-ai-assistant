# ViewSense live demo script (DRAFT)

The current three-minute script and Wi-Fi backup are maintained in `presentation-outline.md`. Use `docs/RUNBOOK-local-demo.md` for setup and shutdown.

## Evidence to state exactly

| Item | Presentation status |
|---|---|
| Real phone → LiveKit → dashboard video | **VERIFIED on 2026-11-18** |
| Real YOLO11n on the live stream | **VERIFIED**: laptop, person, and bottle; about one analysed frame/s |
| CLIP embeddings during that run | **VERIFIED ENABLED** |
| OCR during that run | **NOT VERIFIED**: OCR was off |
| Box overlay and optional object announcements | **MERGED; PHYSICAL-DEVICE TEST NOT VERIFIED** |

Always mention that boxes may lag 1–2 seconds and that occasional false or duplicate detections can occur, including “person x2”. If Wi-Fi fails, label the backup results as offline evidence and do not imply that the current live connection worked.
