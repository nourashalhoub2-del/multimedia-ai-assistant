"""Frame change score from a downscaled thumbnail + histogram (Pillow/numpy only).

The signature is tiny (16x16 grayscale + 32-bin histogram) and holds no
recognisable image content; only the latest signature per session is kept in
memory and it is dropped with the session.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image

_THUMB = 16
_BINS = 32


@dataclass(frozen=True)
class FrameSignature:
    thumb: np.ndarray  # (16, 16) float32 in [0, 1]
    hist: np.ndarray  # (32,) float32, sums to 1


def frame_signature(rgb: bytes, width: int, height: int) -> FrameSignature:
    if width < 1 or height < 1 or len(rgb) != width * height * 3:
        raise ValueError("rgb buffer does not match width x height x 3")
    gray = Image.frombytes("RGB", (width, height), rgb).convert("L")
    thumb = np.asarray(gray.resize((_THUMB, _THUMB), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
    hist, _ = np.histogram(np.asarray(gray, dtype=np.uint8), bins=_BINS, range=(0, 256))
    hist = hist.astype(np.float32)
    hist /= max(float(hist.sum()), 1.0)
    return FrameSignature(thumb=thumb, hist=hist)


@dataclass(frozen=True)
class FrameTexture:
    """How flat a frame is, from a small averaged thumbnail (noise is averaged out).

    ``contrast``: luminance standard deviation in 0..255. ``edge_density``: share
    of neighbouring thumbnail pixels that differ by more than ``_EDGE_STEP`` levels.
    ``brightness``: mean luminance in 0..1. Only these numbers are kept.
    """

    contrast: float
    edge_density: float
    brightness: float


_TEXTURE_SIZE = (48, 36)
_EDGE_STEP = 10.0


def frame_texture(rgb: bytes, width: int, height: int) -> FrameTexture:
    if width < 2 or height < 2 or len(rgb) != width * height * 3:
        raise ValueError("rgb buffer does not match width x height x 3")
    gray = Image.frombytes("RGB", (width, height), rgb).convert("L")
    thumb = np.asarray(gray.resize(_TEXTURE_SIZE, Image.Resampling.BOX), dtype=np.float32)
    dx = np.abs(np.diff(thumb, axis=1)) > _EDGE_STEP
    dy = np.abs(np.diff(thumb, axis=0)) > _EDGE_STEP
    edges = (int(dx.sum()) + int(dy.sum())) / max(1, dx.size + dy.size)
    return FrameTexture(
        contrast=round(float(thumb.std()), 3),
        edge_density=round(edges, 4),
        brightness=round(float(thumb.mean()) / 255.0, 4),
    )


def change_score(a: FrameSignature, b: FrameSignature) -> float:
    """0 = identical, 1 = completely different (layout and brightness distribution)."""
    layout = float(np.mean(np.abs(a.thumb - b.thumb)))  # [0, 1]
    distribution = float(np.sum(np.abs(a.hist - b.hist))) / 2.0  # total variation, [0, 1]
    return round(min(1.0, max(0.0, 0.5 * layout + 0.5 * distribution)), 4)
