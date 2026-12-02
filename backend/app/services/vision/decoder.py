"""Pillow image decoder: executes a ``PreprocessPlan`` on real pixels.

Guarantees (in addition to ``image_validation``, which runs first):
  * the decoded format must equal the sniffed format (no polyglot surprises);
  * the decoded size must equal the validated header size, so a file cannot
    declare one canvas in its header and decode to another;
  * Pillow's own decompression-bomb guard is set to the validated pixel bound
    for the duration of the decode;
  * truncated / corrupt data raises ``ImageValidationError("corrupt")`` with no
    content in the message;
  * orientation is applied from the PLAN (derived from EXIF during
    validation), then the image is resized to the plan's target size and
    converted to 8-bit RGB;
  * pixels stay in memory and are returned only to the caller.

``frame_quality`` derives brightness / sharpness signals so answers can say
"the image is too dark to read" instead of "there is no text".
"""

from __future__ import annotations

import io
import threading
from dataclasses import dataclass

from app.services.vision.image_validation import ImageValidationError
from app.services.vision.preprocessing import (
    DecodedImage,
    PreprocessingUnavailable,
    PreprocessPlan,
)

_PIL_FORMAT = {"JPEG": "jpeg", "PNG": "png", "WEBP": "webp", "MPO": "jpeg"}
# Pillow's MAX_IMAGE_PIXELS is process-global; serialise changes to it.
_BOMB_GUARD_LOCK = threading.Lock()


def _require_pillow():
    try:
        from PIL import Image, ImageOps  # noqa: F401
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise PreprocessingUnavailable("Pillow is not installed.") from exc
    return Image


class PillowDecoder:
    """``ImageDecoder`` implementation backed by Pillow (lazy import)."""

    name = "pillow"

    def __init__(self, *, max_pixels: int = 12_000_000, resample: str = "bilinear") -> None:
        if max_pixels < 1:
            raise ValueError("max_pixels must be positive")
        Image = _require_pillow()
        self._max_pixels = max_pixels
        self._resample = {
            "nearest": Image.Resampling.NEAREST,
            "bilinear": Image.Resampling.BILINEAR,
            "lanczos": Image.Resampling.LANCZOS,
        }[resample]
        import PIL

        self.version = f"pillow-{PIL.__version__}"

    def decode(self, data: bytes, plan: PreprocessPlan) -> DecodedImage:
        Image = _require_pillow()
        with _BOMB_GUARD_LOCK:
            previous = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = self._max_pixels
            try:
                img = self._open(Image, data, plan)
            finally:
                Image.MAX_IMAGE_PIXELS = previous
        try:
            img = _apply_orientation(Image, img, plan)
            if img.size != plan.upright_size:
                raise ImageValidationError("corrupt", "Image orientation does not match its header.")
            if img.mode != "RGB":
                img = _to_rgb(Image, img)
            if img.size != plan.target_size:
                img = img.resize(plan.target_size, self._resample)
            rgb = img.tobytes()
        finally:
            img.close()
        return DecodedImage(width=plan.target_size[0], height=plan.target_size[1], rgb=rgb)

    def _open(self, Image, data: bytes, plan: PreprocessPlan):
        try:
            img = Image.open(io.BytesIO(data))
            fmt = _PIL_FORMAT.get(img.format or "")
            if fmt is None:
                raise ImageValidationError("unsupported_format", "Unsupported image format.")
            if img.size != plan.source_size:
                raise ImageValidationError("corrupt", "Decoded size does not match the image header.")
            if getattr(img, "n_frames", 1) > 1 and fmt != "jpeg":
                img.seek(0)  # animated WebP/APNG: analyse the first frame only
            img.load()
            return img
        except ImageValidationError:
            raise
        except Image.DecompressionBombError as exc:
            raise ImageValidationError("too_many_pixels", "Image has too many pixels.") from exc
        except (OSError, ValueError, SyntaxError, EOFError) as exc:
            raise ImageValidationError("corrupt", "Image data is corrupt or truncated.") from exc


def _to_rgb(Image, img):
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        rgba.close()
        return background
    if img.mode == "I;16" or img.mode == "I":
        # 16-bit greyscale PNG: scale to 8 bits rather than clipping.
        return img.point(lambda v: v / 256).convert("L").convert("RGB")
    return img.convert("RGB")


def _apply_orientation(Image, img, plan: PreprocessPlan):
    # Plan semantics: rotate CLOCKWISE first, then mirror horizontally
    # (EXIF 5 = rotate 90 CW + mirror = transpose). Pillow's ROTATE_n is CCW.
    op = {
        90: Image.Transpose.ROTATE_270,
        180: Image.Transpose.ROTATE_180,
        270: Image.Transpose.ROTATE_90,
    }.get(plan.rotate_degrees)
    if op is not None:
        img = img.transpose(op)
    if plan.mirror:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return img


# ----- quality ------------------------------------------------------------------------


@dataclass(frozen=True)
class FrameQuality:
    """Cheap, content-free image quality signals.

    ``brightness``: mean luma in [0, 1]. ``sharpness``: variance of a Laplacian
    response on the luma channel, normalised into [0, 1]. ``score`` combines
    both; it is a heuristic, not a calibrated probability.
    """

    brightness: float
    sharpness: float
    score: float
    mild_blur: bool = False
    blur_min_sharpness: float = 0.08

    @property
    def too_dark(self) -> bool:
        return self.brightness < 0.12

    @property
    def overexposed(self) -> bool:
        return self.brightness > 0.95

    @property
    def blurry(self) -> bool:
        return self.sharpness < self.blur_min_sharpness

    @property
    def issues(self) -> tuple[str, ...]:
        out = []
        if self.too_dark:
            out.append("image_too_dark")
        if self.overexposed:
            out.append("image_overexposed")
        if self.blurry:
            out.append("image_blurry")
            if self.mild_blur:
                out.append("image_mild_blur")
        return tuple(out)


_SHARPNESS_SCALE = 400.0  # Laplacian variance at which an image counts as "sharp" (=1.0)


def frame_quality(image: DecodedImage, *, mild_blur_tolerance: bool = False, blur_min_sharpness: float = 0.08) -> FrameQuality | None:
    """Return quality signals, or None when numpy is unavailable."""
    try:
        import numpy as np
    except ImportError:  # pragma: no cover - depends on environment
        return None
    rgb = np.frombuffer(image.rgb, dtype=np.uint8).reshape(image.height, image.width, 3)
    luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    brightness = float(luma.mean() / 255.0)
    if image.width >= 3 and image.height >= 3:
        lap = (
            -4.0 * luma[1:-1, 1:-1]
            + luma[:-2, 1:-1]
            + luma[2:, 1:-1]
            + luma[1:-1, :-2]
            + luma[1:-1, 2:]
        )
        sharpness = float(min(1.0, lap.var() / _SHARPNESS_SCALE))
    else:
        sharpness = 0.0
    exposure = 1.0 - min(1.0, abs(brightness - 0.5) * 2.0) ** 2
    score = round(max(0.0, min(1.0, 0.5 * exposure + 0.5 * sharpness)), 4)
    # Local synthetic calibration only: mild examples scored 0.0202–0.1095,
    # severe examples 0.0013–0.0027. Keep the original blur issue/score so
    # downstream answers retain uncertainty; only qualify the dashboard advisory.
    mild_blur = mild_blur_tolerance and 0.01 <= sharpness < blur_min_sharpness
    return FrameQuality(round(brightness, 4), round(sharpness, 4), score, mild_blur, blur_min_sharpness)
