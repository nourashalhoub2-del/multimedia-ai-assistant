#!/usr/bin/env python3
"""Export an open-vocabulary YOLO-World model to ONNX with a fixed custom vocabulary.

Run by the USER in a SEPARATE venv (backend/.yoloworld-venv, gitignored) because it needs
``ultralytics`` + PyTorch, which the backend does not depend on. See docs/yolo-world-setup.md.

    backend\\.yoloworld-venv\\Scripts\\python scripts\\export_yolo_world.py

The exported ONNX embeds the vocabulary as Ultralytics ``names`` metadata and has the
YOLOv8 output layout [1, 4 + N, 8400], which backend/app/services/vision/onnx_yolo.py
already reads (VISION_DETECTOR=yolo_onnx). Nothing is written into the repository.

Note: on first use Ultralytics fetches the YOLO-World weights and the CLIP text encoder
used by ``set_classes`` if they are not already present locally.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
DEFAULT_VOCAB = _REPO / "scripts" / "yolo_world_vocabulary.txt"
DEFAULT_OUT = Path(r"C:\viewsense-models\yolo-world\yolo-world-s.onnx")
DEFAULT_OPSET = 17  # well within onnxruntime 1.32 support


def load_vocabulary(path: Path) -> list[str]:
    names: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        name = " ".join(line.split("#", 1)[0].strip().lower().split())
        if name and name not in names:
            names.append(name)
    if not names:
        raise ValueError(f"vocabulary is empty: {path}")
    return names


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export YOLO-World (custom vocabulary) to ONNX.")
    parser.add_argument("--weights", default="yolov8s-worldv2.pt", help="YOLO-World weights file or name")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCAB)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--opset", type=int, default=DEFAULT_OPSET)
    args = parser.parse_args(argv)

    if _REPO in args.out.resolve().parents:
        print("ERROR --out must be outside the repository (model weights are never committed)")
        return 2
    try:
        from ultralytics import YOLO, YOLOWorld
    except ImportError:
        print("ERROR ultralytics is not installed in this interpreter. Use backend\\.yoloworld-venv (see docs/yolo-world-setup.md).")
        return 2

    classes = load_vocabulary(args.vocab)
    print(f"Vocabulary: {len(classes)} classes from {args.vocab.name}")

    with tempfile.TemporaryDirectory(prefix="yoloworld-export-") as tmp:
        custom_pt = Path(tmp) / "yolo-world-custom.pt"
        model = YOLOWorld(args.weights)
        model.set_classes(classes)
        model.save(str(custom_pt))  # bakes the vocabulary into the checkpoint
        exported = Path(YOLO(str(custom_pt)).export(format="onnx", imgsz=args.imgsz, opset=args.opset, dynamic=False))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(exported), args.out)

    size_mb = args.out.stat().st_size / 1_048_576
    print(f"OK wrote {args.out} ({size_mb:.1f} MB)")
    try:  # optional self-check of what the backend provider will read
        import ast

        import onnxruntime as ort

        session = ort.InferenceSession(str(args.out), providers=["CPUExecutionProvider"])
        names = ast.literal_eval(session.get_modelmeta().custom_metadata_map.get("names", "{}"))
        shape = session.get_outputs()[0].shape
        print(f"Check: {len(names)} classes in 'names' metadata; output shape {shape} (expected [1, {4 + len(classes)}, 8400])")
        if len(names) != len(classes):
            print("WARNING class count in the ONNX metadata differs from the vocabulary")
            return 1
    except ImportError:
        print(f"Classes: {len(classes)} (install onnxruntime in this venv to self-check the export)")
    print("Next: set VISION_DETECTOR_MODEL_PATH to this file in your local .env (see docs/yolo-world-setup.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
