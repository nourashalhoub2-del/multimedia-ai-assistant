"""Benchmark inputs generated at run time (no media files are committed).

* Scene images are drawn with Pillow from ``data/retrieval_scenes.json``.
* OCR images reuse ``backend/tests/fixtures`` (rendered EN cases + AR PNGs).
* Golden QA evidence is built from ``data/golden_qa.json``.
* Audio is synthetic 16 kHz PCM WAV (not speech; latency only).
"""

from __future__ import annotations

import io
import json
import math
import random
import struct
import wave
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from app.schemas.evidence import (
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
TEST_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "tests" / "fixtures"
_FULL_BOX = BoundingBox(x_min=0.2, y_min=0.2, x_max=0.8, y_max=0.8)


def load_json(name: str) -> dict:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def render_scene(scene: dict, size: tuple[int, int]) -> bytes:
    img = Image.new("RGB", size, tuple(scene["bg"]))
    draw = ImageDraw.Draw(img)
    for kind, box, colour in scene.get("shapes", []):
        if kind == "rect":
            draw.rectangle(box, fill=tuple(colour))
        elif kind == "ellipse":
            draw.ellipse(box, fill=tuple(colour))
        else:
            raise ValueError(f"unknown shape {kind!r}")
    for x, y, text, colour in scene.get("text", []):
        draw.text((x, y), text, fill=tuple(colour), font_size=56)
    return _png(img)


@dataclass(frozen=True)
class GalleryImage:
    id: str
    source: str  # "scene" | "tests/fixtures"
    data: bytes


def retrieval_gallery() -> list[GalleryImage]:
    spec = load_json("retrieval_scenes.json")
    size = tuple(spec["size"])
    items = [GalleryImage(s["id"], "scene", render_scene(s, size)) for s in spec["scenes"]]

    from tests.fixtures.ocr_render import render_fixture_by_id

    for case_id in spec.get("ocr_fixtures", []):
        items.append(GalleryImage(f"ocr:{case_id}", "tests/fixtures", render_fixture_by_id(case_id)))
    for name in spec.get("ocr_png_fixtures", []):
        path = TEST_FIXTURES_DIR / name
        if path.is_file():
            items.append(GalleryImage(f"ocr:{path.stem}", "tests/fixtures", path.read_bytes()))
    return items


def perturbations() -> list[str]:
    return list(load_json("retrieval_scenes.json")["perturbations"])


def perturb(data: bytes, kind: str) -> bytes:
    """Deterministic photometric/geometric perturbation of an image."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = img.size
    if kind == "brightness_0.7":
        out = ImageEnhance.Brightness(img).enhance(0.7)
    elif kind == "shift_crop_8pct":
        dx, dy = int(w * 0.08), int(h * 0.08)
        out = img.crop((dx, dy, w, h)).resize((w, h), Image.Resampling.BILINEAR)
    elif kind == "blur_r2":
        out = img.filter(ImageFilter.GaussianBlur(radius=2))
    elif kind == "zoom_center_70pct":
        dx, dy = int(w * 0.15), int(h * 0.15)
        out = img.crop((dx, dy, w - dx, h - dy)).resize((w, h), Image.Resampling.BILINEAR)
    elif kind == "dark_0.35":
        out = ImageEnhance.Brightness(img).enhance(0.35)
    elif kind == "occlude_quarter":
        out = img.copy()
        ImageDraw.Draw(out).rectangle((0, h // 2, w // 2, h), fill=(128, 128, 128))
    elif kind == "jpeg_q35":
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=35)
        return buf.getvalue()
    else:
        raise ValueError(f"unknown perturbation {kind!r}")
    return _png(out)


def speed_images(count: int = 5) -> list[bytes]:
    spec = load_json("retrieval_scenes.json")
    size = tuple(spec["size"])
    return [render_scene(s, size) for s in spec["scenes"][:count]]


def synthetic_wav(seconds: float = 3.0, *, rate: int = 16000, seed: int = 7) -> bytes:
    """Low-level tone + noise (not speech): exercises decode/inference latency only."""
    rng = random.Random(seed)
    frames = int(seconds * rate)
    samples = (
        int(1200 * math.sin(2 * math.pi * 220 * i / rate) + rng.randint(-300, 300))
        for i in range(frames)
    )
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(b"".join(struct.pack("<h", s) for s in samples))
    return buf.getvalue()


def golden_frame_evidence(
    frame: dict,
    *,
    session_id: UUID,
    now: datetime,
) -> FrameEvidence:
    """FrameEvidence (with pipeline provenance) from one golden-set frame spec."""
    ocr = [
        OcrLine(text=text, confidence=conf, bbox=_FULL_BOX) for text, conf in frame.get("ocr", [])
    ]
    detections = [
        ObjectDetection(label=label, confidence=conf, bbox=_FULL_BOX)
        for label, conf in frame.get("detections", [])
    ]
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=now - timedelta(seconds=float(frame.get("offset_s", 0))),
        quality_score=0.3 if frame.get("quality_issues") else 0.85,
        ocr_lines=ocr,
        detections=detections,
        storage_ref=None,
        provenance=EvidenceProvenance(
            pipeline_version="benchmark-golden/1",
            processed_width=640,
            processed_height=480,
            detection=AnalysisRun(provider="golden-fixture", model_version="1", status="ok"),
            ocr=AnalysisRun(provider="golden-fixture", model_version="1", status="ok"),
            quality_issues=list(frame.get("quality_issues", [])),
        ),
    )


def benchmark_consent(now: datetime):
    """Camera-only consent for synthetic benchmark sessions (no media persistence)."""
    from app.schemas.sessions import ConsentRecord

    return ConsentRecord(policy_version="benchmark", camera=True, recorded_at=now - timedelta(minutes=5))
