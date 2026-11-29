# Optional YOLO-World detector (open vocabulary)

YOLO11n only knows the 80 COCO classes (no door, window, stairs, exit sign…).
YOLO-World is exported once with a **fixed custom vocabulary**
(`scripts/yolo_world_vocabulary.txt`, 114 classes) to ONNX. The existing
`yolo_onnx` provider reads the class names from the ONNX metadata, so **no
backend code or new backend dependency is needed** to use it.

Status: the local YOLOv8s-worldv2 ONNX (Ultralytics 8.4.216) was compared with
YOLOv8n on 30 existing synthetic/self-made fixtures on 2026-11-25. WorldDetect
now uses the export's bilinear resize; existing YOLOv8n preprocessing is preserved.
This does not establish quality on Samsung camera scenes. See the
[investigation and scores](results/yolo-world-investigation-2026-11-25.md).

## 1. Export (once, on the laptop)

PyTorch + Ultralytics live in a separate, gitignored venv; the backend venv is untouched.

```powershell
cd <repo-root>
py -3.12 -m venv backend\.yoloworld-venv
backend\.yoloworld-venv\Scripts\python -m pip install --upgrade pip
backend\.yoloworld-venv\Scripts\python -m pip install ultralytics onnx onnxruntime
backend\.yoloworld-venv\Scripts\python scripts\export_yolo_world.py
```

- On first run Ultralytics downloads `yolov8s-worldv2.pt` and the CLIP text
  encoder used by `set_classes` (internet needed once).
- Output: `C:\viewsense-models\yolo-world\yolo-world-s.onnx` (outside the repo;
  never commit it). The script prints file size, class count and output shape
  (expected `[1, 118, 8400]` = 4 box values + 114 classes).
- To change classes, edit the vocabulary file and export again. Options:
  `--weights`, `--vocab`, `--out`, `--imgsz 640`, `--opset 17`.

## 2. Use it (local `.env`, not committed)

```dotenv
VISION_DETECTOR=yolo_onnx
VISION_DETECTOR_MODEL_PATH=C:\viewsense-models\yolo-world\yolo-world-s.onnx
VISION_DETECTOR_MIN_CONFIDENCE=0.35
```

Restart uvicorn. `GET /api/v1/capabilities` should show `object_detection` ready.
Vocabulary membership does not guarantee detection of doors, windows or stairs.
For the existing local demo, use the rollback launcher in the investigation.

The example retains the existing demo's 0.35 threshold. The measured World
laptop/chair scores were lower than YOLOv8n's on these fixtures; this is not a
reason to lower thresholds without representative positive and negative images.

## 3. Alerts

- A box labelled **`closed door`** with confidence ≥ `AlertPolicy.detector_closed_door_min_confidence`
  (0.5) raises the existing `closed_door` alert ("Possibly a closed door ahead."),
  in addition to the OpenCLIP whole-image check (the higher score is used).
- `door`, `open door`, `window`, `stairs` … boxes are **not** treated as closed doors;
  they appear as normal `new_object` alerts ("New object in view: window").
- Alerts describe what may be visible; they are not guidance on where to walk.

## CPU speed (expectation, not measured)

YOLOv8s-World is a "small" model (~3× the compute of YOLO11n). On this laptop
YOLO11n takes ~90 ms per frame, so expect roughly **200–400 ms** per frame on
CPU at 640 px. The 1 FPS sampler and the inference gate still apply. Measure with
`python -m benchmarks.run --providers real --stages detection --dataset fixtures/real` (from `backend/`) before demos.

## License

Ultralytics (YOLO-World implementation, YOLOv8-World weights) is **AGPL-3.0**,
the same license family as the YOLO11 model already used. CLIP (text encoder,
used only at export time) is MIT. No face or identity classes are in the vocabulary.
