"""Startup-only synthetic inference. No session, storage, network or camera."""
from __future__ import annotations

import logging
import time

from app.services.inference_gate import heavy_inference
from app.services.vision.preprocessing import DecodedImage

logger = logging.getLogger(__name__)


def warmup_pipeline(pipeline) -> dict[str, float]:
    if not any((pipeline.detector, pipeline.ocr, pipeline.embedder)):
        return {}
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=40)
    draw.text((35, 170), "VIEW SENSE TEST 123", fill="black", font=font)
    decoded = DecodedImage(image.width, image.height, image.tobytes())
    timings = {}

    def run(stage, fn):
        started = time.perf_counter()
        logger.info("vision_warmup_start stage=%s", stage)
        with heavy_inference("warmup_" + stage):
            fn()
        timings[stage] = round((time.perf_counter() - started) * 1000, 2)
        logger.warning("vision_warmup_complete stage=%s elapsed_ms=%.2f", stage, timings[stage])

    if pipeline.detector is not None:
        run("detection", lambda: pipeline.detector.detect(decoded))
    if pipeline.ocr is not None:
        warm = getattr(pipeline.ocr, "warmup", None)
        run("ocr", lambda: warm(decoded) if callable(warm) else pipeline.ocr.read(decoded, pipeline.ocr.languages))
    if pipeline.embedder is not None:
        run("embedding", lambda: pipeline.embedder.embed_rgb(decoded.rgb, decoded.width, decoded.height))
        text = getattr(pipeline.embedder, "embed_text", None)
        if callable(text):
            run("embedding_text", lambda: text("a closed door"))
    pipeline._ocr_first_call_pending = False
    return timings
