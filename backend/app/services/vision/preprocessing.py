"""Deterministic preprocessing plan + decoder port.

The PLAN (orientation fix, aspect-preserving resize, colour space) is pure and
fully tested. Executing it on pixels needs an image decoder; none is installed
in this environment (no Pillow/OpenCV), so the default decoder reports itself
unavailable instead of pretending. A real decoder plugs in via ``ImageDecoder``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from app.services.vision.image_validation import ValidatedImage

# EXIF orientation -> (rotate degrees clockwise, mirror horizontally) to make upright.
_ORIENTATION_OPS: dict[int, tuple[int, bool]] = {
    1: (0, False),
    2: (0, True),
    3: (180, False),
    4: (180, True),
    5: (90, True),
    6: (90, False),
    7: (270, True),
    8: (270, False),
}


@dataclass(frozen=True)
class PreprocessPlan:
    source_size: tuple[int, int]
    rotate_degrees: int
    mirror: bool
    upright_size: tuple[int, int]
    target_size: tuple[int, int]
    scale: float
    color_space: Literal["RGB"] = "RGB"

    @property
    def is_identity(self) -> bool:
        return self.rotate_degrees == 0 and not self.mirror and self.target_size == self.source_size


def plan_preprocessing(image: ValidatedImage, *, max_side: int = 1280) -> PreprocessPlan:
    """Upright first, then shrink so the longer side is <= max_side (never upscale)."""
    if max_side < 16:
        raise ValueError("max_side must be >= 16")
    rotate, mirror = _ORIENTATION_OPS.get(image.exif_orientation, (0, False))
    upright = image.display_size
    longest = max(upright)
    scale = min(1.0, max_side / longest)
    target = (max(1, round(upright[0] * scale)), max(1, round(upright[1] * scale)))
    return PreprocessPlan(
        source_size=(image.width, image.height),
        rotate_degrees=rotate,
        mirror=mirror,
        upright_size=upright,
        target_size=target,
        scale=scale,
    )


@dataclass(frozen=True)
class DecodedImage:
    """RGB pixels in memory only; never persisted by the pipeline."""

    width: int
    height: int
    rgb: bytes

    def __post_init__(self) -> None:
        if len(self.rgb) != self.width * self.height * 3:
            raise ValueError("decoded buffer size does not match dimensions")


class PreprocessingUnavailable(RuntimeError):
    """No image decoder is installed/approved; inference cannot run on pixels."""


class ImageDecoder(Protocol):
    name: str

    def decode(self, data: bytes, plan: PreprocessPlan) -> DecodedImage:
        """Decode, apply orientation and resize per ``plan``; return RGB pixels."""
        ...


class UnavailableDecoder:
    name = "none"

    def decode(self, data: bytes, plan: PreprocessPlan) -> DecodedImage:
        raise PreprocessingUnavailable(
            "No image decoder is installed. Pillow or OpenCV is required (pending approval)."
        )
