"""Offline final-review measurements using existing production/benchmark code.

No servers, database writes, media files or model downloads. Requires the already
installed model runtime; pass local model roots explicitly.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def enhancement_measurements():
    import numpy as np
    from app.services.vision.enhancement import ImageEnhancer
    from app.services.vision.preprocessing import DecodedImage
    from benchmarks.metrics import summarize_latencies

    rows = []
    rng = np.random.default_rng(42)
    for width, height in [(640, 480), (1280, 720)]:
        for case, issues, high in [
            ("normal", (), 255),
            ("dark", ("image_too_dark",), 35),
            ("blurry", ("image_blurry",), 255),
            ("dark_and_blurry", ("image_too_dark", "image_blurry"), 35),
        ]:
            pixels = rng.integers(0, high, (height, width, 3), dtype=np.uint8)
            image = DecodedImage(width, height, pixels.tobytes())
            enhancer = ImageEnhancer()
            enhancer.apply(image, issues)  # untimed warm-up
            samples = []
            for _ in range(10):
                start = perf_counter()
                _, label = enhancer.apply(image, issues)
                samples.append((perf_counter() - start) * 1000)
            rows.append({"size": f"{width}x{height}", "case": case,
                         "tag": label, **summarize_latencies(samples)})
    return {"scope": "Enhancer.apply only; generated RGB arrays, 1 warm-up + 10 calls per case; no inference or phone", "rows": rows}


def thread_measurements(args):
    import torch  # preload before Paddle on Windows
    from app.config import Settings
    from benchmarks.providers import build_real
    from benchmarks.speed import run_speed
    from benchmarks.accuracy import run_accuracy_for
    from benchmarks.metrics import summarize_latencies

    model_root, data_root = Path(args.model_root), Path(args.data_root or args.model_root)
    os.environ.update({
        "VISION_THREADS": str(args.threads),
        "VISION_DETECTOR": "yolo_onnx", "VISION_DEVICE": "cpu",
        "VISION_DETECTOR_MODEL_PATH": str(model_root / "yolo-world/yolo-world-s.onnx"),
        "VISION_OCR": "paddleocr", "VISION_OCR_LANGUAGE": "en",
        "VISION_OCR_DET_MODEL_DIR": str(data_root / "ocr/paddlex-cache/official_models/PP-OCRv5_mobile_det"),
        "VISION_OCR_REC_MODEL_DIR": str(data_root / "ocr/paddlex-cache/official_models/en_PP-OCRv5_mobile_rec"),
        "VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR": str(data_root / "ocr/paddlex-cache/official_models/PP-LCNet_x1_0_textline_ori"),
        "VISION_OCR_SECONDARY_REC_MODEL_DIR": str(data_root / "ocr/paddlex-cache/official_models/arabic_PP-OCRv5_mobile_rec"),
        "VISION_OCR_ENABLE_MKLDNN": "false",
        "EMBEDDING_PROVIDER": "openclip", "EMBEDDING_DEVICE": "cpu",
        "EMBEDDING_MODEL_PATH": str(model_root / "openclip/open_clip_pytorch_model.bin"),
        "VLM_PROVIDER": "grounded", "STT_PROVIDER": "none", "TTS_PROVIDER": "none",
        "VISION_STEP_TIMEOUT_SECONDS": "30", "IMAGE_ENHANCEMENT_ENABLED": "false",
        "SESSION_REGISTRY_BACKEND": "memory", "SESSION_STORE_BACKEND": "memory",
        "VISUAL_MEMORY_BACKEND": "memory", "MEDIA_STREAMING_ENABLED": "false",
        "LIVEKIT_FRAME_SAMPLER_ENABLED": "false", "FRAME_INGESTION_ENABLED": "false",
    })
    # This standalone measurement must not read any developer .env.
    Settings.model_config["env_file"] = None
    providers = build_real()
    try:
        stages = {s.key: {"available": s.available, "reason": s.reason} for s in (
            providers.detector, providers.ocr, providers.embedding)}
        if not all(s["available"] for s in stages.values()):
            return {"status": "NOT RUN", "stages": stages}
        pipeline = providers.vision_pipeline
        frames = []
        original = pipeline.process_frame

        def timed_frame(**kwargs):
            start = perf_counter()
            result = original(**kwargs)
            frames.append({"ms": (perf_counter() - start) * 1000,
                          "status": result.status,
                          "stages": {key: getattr(result.evidence.provenance, key).status
                                     for key in stages} if result.evidence else {}})
            return result

        pipeline.process_frame = timed_frame
        run_speed(providers, 1)  # existing harness: 5 untimed warm-up images
        frames.clear()
        speed, _ = run_speed(providers, 2)  # 10 measured complete frames
        accuracy = run_accuracy_for(providers.vlms[0], providers)
        return {
            "status": "RUN", "vision_threads": args.threads,
            "torch_threads_after_model_initialization": torch.get_num_threads(),
            "scope": "Existing run_speed + run_accuracy_for; 5 warm-up/10 measured synthetic frames; 20 structured golden questions. In-memory storage; no LiveKit, STT/TTS or phone. Existing backend may be running on host.",
            "stages": stages, "frame": summarize_latencies([f["ms"] for f in frames]),
            "frame_runs": frames, "speed": speed,
            "question": accuracy.get("question_latency"),
            "question_status": accuracy["status"],
        }
    finally:
        providers.close()


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--threads", type=int, choices=[1, 4])
    parser.add_argument("--model-root")
    parser.add_argument("--data-root")
    parser.add_argument("--enhancement-only", action="store_true")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if not args.enhancement_only and (args.threads is None or not args.model_root):
        parser.error("--threads and --model-root required for inference measurements")
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                      PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True",
                      OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    result = enhancement_measurements() if args.enhancement_only else thread_measurements(args)
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Measurement saved:", Path(args.out).name)


if __name__ == "__main__":
    main()
