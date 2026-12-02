"""Offline YOLO comparison; reads existing images/models and never saves pixels.

Run with the backend interpreter. No downloads or Ultralytics dependency.
The reference uses Ultralytics' fixed-size RGB letterbox (OpenCV INTER_LINEAR).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from app.services.vision.onnx_yolo import (  # noqa: E402
    OnnxYoloDetector, decode_output, letterbox, unletterbox,
)
from app.services.vision.preprocessing import DecodedImage  # noqa: E402
from app.services.vision.providers import (  # noqa: E402
    DetectionConfig, RawDetection, normalize_detections,
)


def reference_tensor(image, lb):
    rgb = np.frombuffer(image.rgb, np.uint8).reshape(image.height, image.width, 3)
    w, h = lb.input_size
    resized = cv2.resize(rgb, (round(image.width * lb.scale), round(image.height * lb.scale)),
                         interpolation=cv2.INTER_LINEAR)
    canvas = np.full((h, w, 3), 114, np.uint8)
    left, top = int(lb.pad_x), int(lb.pad_y)
    canvas[top:top + resized.shape[0], left:left + resized.shape[1]] = resized
    return np.ascontiguousarray(canvas.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, action="append", required=True)
    parser.add_argument("--image", type=Path, action="append")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    images = args.image or sorted((REPO / "backend/benchmarks/fixtures/real").glob("*.jpg"))
    # Existing launcher settings; no threshold tuning. No .env or services loaded.
    config = DetectionConfig(min_confidence=0.35)
    report = {"prefilter": 0.25, "final_threshold": 0.35, "iou": 0.45, "models": []}
    for path in args.model:
        detector = OnnxYoloDetector(path.resolve(), intra_op_threads=1)
        meta = detector._session.get_modelmeta().custom_metadata_map
        entry = {"model": path.name, "metadata": meta, "images": []}
        report["models"].append(entry)
        print(f"\nMODEL {path.name}: {len(detector._names)} labels, {meta.get('version')}", flush=True)
        for path in images:
            with Image.open(path) as source:
                rgb = ImageOps.exif_transpose(source).convert("RGB")
                # Same upstream maximum size as the pipeline.
                scale = min(1.0, 1280 / max(rgb.size))
                if scale < 1:
                    rgb = rgb.resize(tuple(round(x * scale) for x in rgb.size), Image.Resampling.BILINEAR)
                image = DecodedImage(rgb.width, rgb.height, rgb.tobytes())
            legacy, lb = letterbox(image, detector._input_size)
            current, _ = letterbox(image, detector._input_size, interpolation=detector._interpolation)
            trials = {"legacy_nearest": legacy, "provider": current,
                      "reference_linear": reference_tensor(image, lb)}
            result = {"image": path.name, "size": [image.width, image.height], "trials": {}}
            entry["images"].append(result)
            cached = []
            for mode, tensor in trials.items():
                output = next((out for previous, out in cached if np.array_equal(previous, tensor)), None)
                if output is None:
                    output = detector._session.run(None, {detector._input_name: tensor})[0]
                    cached.append((tensor, output))
                scores = output[0, 4:]
                maxima = scores.max(axis=1)
                top = [(detector._names[int(i)], round(float(maxima[i]), 5))
                       for i in np.argsort(-maxima)[:8]]
                boxes, kept_scores, classes = decode_output(
                    output, num_classes=len(detector._names), score_threshold=0.25,
                    iou_threshold=0.45, max_detections=100)
                boxes = unletterbox(boxes, lb)
                raw = [RawDetection(detector._names[int(c)], float(s), tuple(map(float, b)))
                       for b, s, c in zip(boxes, kept_scores, classes)
                       if b[2] - b[0] >= 1 and b[3] - b[1] >= 1]
                final = normalize_detections(raw, allowed_labels=detector.labels,
                                            width=image.width, height=image.height, config=config)
                item = {"top_class_maxima_before_filter": top,
                        "anchors_above_prefilter": int((scores.max(axis=0) >= 0.25).sum()),
                        "after_nms": [(d.label, round(d.confidence, 5)) for d in raw],
                        "final": [(d.label, round(d.confidence, 5)) for d in final]}
                result["trials"][mode] = item
                print(f"{path.name} {mode}: raw={top[:5]} "
                      f"prefilter={item['anchors_above_prefilter']} "
                      f"nms={item['after_nms']} final={item['final']}", flush=True)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
