"""Generate the committed, people-free real-vision benchmark fixtures.

The three object source images were created with OpenAI ImageGen for this
project.  Sign images and every degraded variant are generated deterministically
with Pillow.  The source PNGs stay in ignored ``backend/.models``; only resized
JPEG fixtures and their labels are committed.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

BACKEND = Path(__file__).resolve().parents[1]
SOURCE_DIR = BACKEND / ".models" / "fixture_sources"
OUTPUT_DIR = Path(__file__).resolve().parent / "fixtures" / "real"
SIZE = (768, 512)


def _font(size: int) -> ImageFont.FreeTypeFont:
    candidates = (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    )
    for path in candidates:
        if path.is_file():
            return ImageFont.truetype(str(path), size=size)
    raise RuntimeError("Arial or DejaVu Sans is required to regenerate OCR fixtures")


def _fit(image: Image.Image) -> Image.Image:
    image = image.convert("RGB")
    image.thumbnail(SIZE, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", SIZE, "#eeeeee")
    canvas.paste(image, ((SIZE[0] - image.width) // 2, (SIZE[1] - image.height) // 2))
    return canvas


def _sign(text: str, *, foreground: str, background: str, rtl: bool = False) -> Image.Image:
    image = Image.new("RGB", SIZE, background)
    draw = ImageDraw.Draw(image)
    font = _font(112 if len(text) <= 8 else 78)
    rendered = text
    if rtl:
        # This works with Pillow builds that lack libraqm (common on Windows).
        import arabic_reshaper
        from bidi.algorithm import get_display

        rendered = get_display(arabic_reshaper.reshape(text))
    draw.rounded_rectangle((40, 90, 728, 422), radius=28, outline=foreground, width=14)
    draw.text((384, 256), rendered, fill=foreground, font=font, anchor="mm")
    return image


def _save_variants(base: Image.Image, stem: str) -> list[tuple[str, str]]:
    variants = {
        "clean": base,
        "blur": base.filter(ImageFilter.GaussianBlur(radius=3.0)),
        "dark": ImageEnhance.Brightness(base).enhance(0.28),
        "overexposed": ImageEnhance.Brightness(base).enhance(1.85),
    }
    files: list[tuple[str, str]] = []
    for degradation, image in variants.items():
        name = f"{stem}_{degradation}.jpg"
        image.save(OUTPUT_DIR / name, quality=90, optimize=True)
        files.append((name, degradation))

    # Camera-style EXIF rotation: stored pixels are sideways; production
    # preprocessing reads orientation=6 and rotates them back upright.
    rotated = base.transpose(Image.Transpose.ROTATE_90)
    exif = Image.Exif()
    exif[274] = 6
    name = f"{stem}_rotated.jpg"
    rotated.save(OUTPUT_DIR / name, quality=90, optimize=True, exif=exif)
    files.append((name, "rotated"))
    return files


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    groups = [
        {
            "id": "office",
            "image": _fit(Image.open(SOURCE_DIR / "office.png")),
            "objects": ["chair", "door"],
            "text": "",
            "language": None,
            "query": "a wooden chair beside a closed door",
            "source": "OpenAI ImageGen, generated for ViewSense; no people",
        },
        {
            "id": "bottle_cup",
            "image": _fit(Image.open(SOURCE_DIR / "bottle_cup.png")),
            "objects": ["bottle", "cup"],
            "text": "",
            "language": None,
            "query": "a water bottle next to a ceramic cup",
            "source": "OpenAI ImageGen, generated for ViewSense; no people",
        },
        {
            "id": "laptop",
            "image": _fit(Image.open(SOURCE_DIR / "laptop.png")),
            "objects": ["laptop"],
            "text": "",
            "language": None,
            "query": "an open laptop on a plain desk",
            "source": "OpenAI ImageGen, generated for ViewSense; no people",
        },
        {
            "id": "exit_sign",
            "image": _sign("EXIT", foreground="white", background="#147a3b"),
            "objects": [],
            "text": "EXIT",
            "language": "en",
            "query": "a green EXIT sign",
            "source": "Self-made with Pillow",
        },
        {
            "id": "room_204",
            "image": _sign("ROOM 204", foreground="#111111", background="#f4d35e"),
            "objects": [],
            "text": "ROOM 204",
            "language": "en",
            "query": "a yellow ROOM 204 sign",
            "source": "Self-made with Pillow",
        },
        {
            "id": "arabic_exit",
            "image": _sign("مخرج الطوارئ", foreground="white", background="#174a7e", rtl=True),
            "objects": [],
            "text": "مخرج الطوارئ",
            "language": "ar",
            "query": "a blue Arabic emergency exit sign",
            "source": "Self-made with Pillow",
        },
    ]

    records = []
    for group in groups:
        for filename, degradation in _save_variants(group["image"], group["id"]):
            records.append(
                {
                    "id": Path(filename).stem,
                    "file": filename,
                    "group": group["id"],
                    "degradation": degradation,
                    "expected_objects": group["objects"],
                    "expected_text": group["text"],
                    "language": group["language"],
                    "text_query": group["query"],
                    "source": group["source"],
                }
            )

    payload = {
        "schema_version": 1,
        "license_note": "Synthetic/self-made fixtures only; no people, faces, or private imagery.",
        "images": records,
    }
    (OUTPUT_DIR / "labels.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"generated {len(records)} fixtures in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
