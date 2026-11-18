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


def change_score(a: FrameSignature, b: FrameSignature) -> float:
    """0 = identical, 1 = completely different (layout and brightness distribution)."""
    layout = float(np.mean(np.abs(a.thumb - b.thumb)))  # [0, 1]
    distribution = float(np.sum(np.abs(a.hist - b.hist))) / 2.0  # total variation, [0, 1]
    return round(min(1.0, max(0.0, 0.5 * layout + 0.5 * distribution)), 4)
