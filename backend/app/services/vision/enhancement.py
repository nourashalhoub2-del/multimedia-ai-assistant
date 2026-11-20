"""Bonus 2 — enhance dark / low-contrast / blurry frames before OCR and detection.

Pure numpy (no OpenCV dependency). Applied ONLY when the frame is flagged:

* ``image_too_dark`` or low contrast -> CLAHE on the CIELAB L channel + adaptive gamma
* ``image_blurry``                   -> mild unsharp mask

The enhanced copy is used for OCR/YOLO only; the original decoded frame is kept
for embeddings, previews and anything displayed. Off by default
(``IMAGE_ENHANCEMENT_ENABLED=false``). Enhancement does not claim the image
became reliable; quality issues are still reported unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.services.vision.preprocessing import DecodedImage

LOW_CONTRAST_STD = 0.08  # luma std (0..1) below which a frame counts as low contrast


@dataclass(frozen=True)
class EnhancementPlan:
    clahe_gamma: bool
    unsharp: bool

    @property
    def label(self) -> str | None:
        steps = (["clahe+gamma"] if self.clahe_gamma else []) + (["unsharp"] if self.unsharp else [])
        return "+".join(steps) or None


def _rgb_array(image: DecodedImage) -> np.ndarray:
    return np.frombuffer(image.rgb, dtype=np.uint8).reshape(image.height, image.width, 3)


def luma_contrast(rgb: np.ndarray) -> float:
    luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    return float(luma.std() / 255.0)


def plan_enhancement(quality_issues: tuple[str, ...] | list[str], rgb: np.ndarray | None = None) -> EnhancementPlan:
    """Only-when-flagged decision. ``rgb`` (optional) enables the low-contrast check."""
    issues = set(quality_issues)
    low_contrast = rgb is not None and luma_contrast(rgb) < LOW_CONTRAST_STD and "image_overexposed" not in issues
    return EnhancementPlan(
        clahe_gamma="image_too_dark" in issues or low_contrast,
        unsharp="image_blurry" in issues,
    )


# ----- colour space (sRGB D65 <-> CIELAB) -------------------------------------------------

_M = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
_M_INV = np.linalg.inv(_M)
_WHITE = np.array([0.95047, 1.0, 1.08883])


def rgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    c = rgb.astype(np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = lin @ _M.T / _WHITE
    f = np.where(xyz > (6 / 29) ** 3, np.cbrt(xyz), xyz / (3 * (6 / 29) ** 2) + 4 / 29)
    L = 116 * f[..., 1] - 16
    a = 500 * (f[..., 0] - f[..., 1])
    b = 200 * (f[..., 1] - f[..., 2])
    return np.stack([L, a, b], axis=-1)


def lab_to_rgb(lab: np.ndarray) -> np.ndarray:
    fy = (lab[..., 0] + 16) / 116
    f = np.stack([fy + lab[..., 1] / 500, fy, fy - lab[..., 2] / 200], axis=-1)
    d = 6 / 29
    xyz = np.where(f > d, f**3, 3 * d * d * (f - 4 / 29)) * _WHITE
    lin = np.clip(xyz @ _M_INV.T, 0.0, 1.0)
    c = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    return np.clip(np.rint(c * 255.0), 0, 255).astype(np.uint8)


# ----- steps --------------------------------------------------------------------------------


def clahe(channel: np.ndarray, *, tiles: int = 8, clip_limit: float = 2.0) -> np.ndarray:
    """CLAHE on a uint8 channel: clipped per-tile histograms, bilinear LUT interpolation."""
    h, w = channel.shape
    ty, tx = max(1, min(tiles, h)), max(1, min(tiles, w))
    ys = np.linspace(0, h, ty + 1).astype(int)
    xs = np.linspace(0, w, tx + 1).astype(int)
    luts = np.empty((ty, tx, 256), dtype=np.float64)
    for i in range(ty):
        for j in range(tx):
            tile = channel[ys[i]:ys[i + 1], xs[j]:xs[j + 1]]
            hist = np.bincount(tile.ravel(), minlength=256).astype(np.float64)
            limit = max(1.0, clip_limit * tile.size / 256.0)
            excess = np.maximum(hist - limit, 0).sum()
            hist = np.minimum(hist, limit) + excess / 256.0
            cdf = hist.cumsum()
            luts[i, j] = (cdf - cdf[0]) / max(cdf[-1] - cdf[0], 1e-9) * 255.0
    # Tile centres and interpolation weights.
    cy = (ys[:-1] + ys[1:]) / 2.0
    cx = (xs[:-1] + xs[1:]) / 2.0
    gy = np.clip(np.interp(np.arange(h), cy, np.arange(ty)), 0, ty - 1)
    gx = np.clip(np.interp(np.arange(w), cx, np.arange(tx)), 0, tx - 1)
    y0 = np.floor(gy).astype(int)
    x0 = np.floor(gx).astype(int)
    y1 = np.minimum(y0 + 1, ty - 1)
    x1 = np.minimum(x0 + 1, tx - 1)
    wy = (gy - y0)[:, None]
    wx = (gx - x0)[None, :]
    v = channel.astype(np.intp)
    Y0, X0, Y1, X1 = y0[:, None], x0[None, :], y1[:, None], x1[None, :]
    top = luts[Y0, X0, v] * (1 - wx) + luts[Y0, X1, v] * wx
    bottom = luts[Y1, X0, v] * (1 - wx) + luts[Y1, X1, v] * wx
    return np.clip(np.rint(top * (1 - wy) + bottom * wy), 0, 255).astype(np.uint8)


def adaptive_gamma(channel: np.ndarray, *, target: float = 0.5) -> np.ndarray:
    """Brighten-only gamma so the channel mean moves towards ``target`` (0..1)."""
    mean = float(channel.mean()) / 255.0
    if mean <= 0.0 or mean >= target:
        return channel
    gamma = float(np.clip(np.log(target) / np.log(mean), 0.4, 1.0))
    lut = np.clip(np.rint(255.0 * (np.arange(256) / 255.0) ** gamma), 0, 255).astype(np.uint8)
    return lut[channel]


def clahe_gamma(rgb: np.ndarray) -> np.ndarray:
    lab = rgb_to_lab(rgb)
    L = np.clip(np.rint(lab[..., 0] * 255.0 / 100.0), 0, 255).astype(np.uint8)
    L = adaptive_gamma(clahe(L))
    lab = lab.copy()
    lab[..., 0] = L.astype(np.float64) * 100.0 / 255.0
    return lab_to_rgb(lab)


def unsharp_mask(rgb: np.ndarray, *, amount: float = 0.6) -> np.ndarray:
    """Mild unsharp mask with a separable 5-tap binomial blur."""
    k = np.array([1, 4, 6, 4, 1], dtype=np.float64) / 16.0
    img = rgb.astype(np.float64)
    pad = np.pad(img, ((2, 2), (2, 2), (0, 0)), mode="edge")
    tmp = sum(k[i] * pad[:, i:i + img.shape[1]] for i in range(5))
    blur = sum(k[i] * tmp[i:i + img.shape[0]] for i in range(5))
    return np.clip(np.rint(img + amount * (img - blur)), 0, 255).astype(np.uint8)


def enhance(image: DecodedImage, plan: EnhancementPlan) -> DecodedImage:
    """Return an enhanced COPY (the input is never modified), or the input when nothing applies."""
    if not (plan.clahe_gamma or plan.unsharp):
        return image
    rgb = _rgb_array(image)
    if plan.clahe_gamma:
        rgb = clahe_gamma(rgb)
    if plan.unsharp:
        rgb = unsharp_mask(rgb)
    return DecodedImage(image.width, image.height, np.ascontiguousarray(rgb).tobytes())


class ImageEnhancer:
    """Pipeline hook: decides from quality issues and returns (image_for_analysis, label)."""

    name = "numpy-enhance"

    def apply(self, image: DecodedImage, quality_issues: tuple[str, ...]) -> tuple[DecodedImage, str | None]:
        plan = plan_enhancement(quality_issues, _rgb_array(image))
        if plan.label is None:
            return image, None
        return enhance(image, plan), plan.label
