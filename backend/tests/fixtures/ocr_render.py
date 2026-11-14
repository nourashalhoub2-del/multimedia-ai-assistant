"""Synthetic OCR test images (PIL). No model inference."""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image, ImageDraw

_MANIFEST = Path(__file__).resolve().parent / "ocr_en_fixtures.json"


def load_ocr_en_fixtures() -> dict:
    return json.loads(_MANIFEST.read_text(encoding="utf-8"))


def render_ocr_case(case: dict) -> bytes:
    render = case["render"]
    width = int(render["width"])
    height = int(render["height"])
    font_size = int(render.get("font_size", 96))
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    if "lines" in render:
        y = int(render.get("y_start", 80))
        spacing = int(render.get("line_spacing", font_size + 40))
        for line in render["lines"]:
            draw.text((40, y), str(line), fill=(0, 0, 0), font_size=font_size)
            y += spacing
    else:
        text = str(render.get("text", ""))
        if text:
            draw.text((40, height // 2 - font_size // 2), text, fill=(0, 0, 0), font_size=font_size)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def render_fixture_by_id(case_id: str) -> bytes:
    data = load_ocr_en_fixtures()
    case = next(c for c in data["cases"] if c["id"] == case_id)
    return render_ocr_case(case)
