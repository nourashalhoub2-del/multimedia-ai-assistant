"""Frame image validation without decoding pixels (stdlib only).

Checks run BEFORE any image decoder or model sees the bytes:
  * format sniffed from magic bytes (never trusts a client MIME type alone);
  * declared MIME, when given, must match the sniffed format;
  * byte size, width, height and total pixel count are bounded (decompression
    bomb guard: a tiny file may declare a huge canvas);
  * structural integrity: JPEG SOI..EOI with a frame header, PNG signature,
    IHDR CRC and IEND chunk, WebP RIFF size;
  * EXIF orientation (JPEG APP1) is read so later steps can normalise rotation;
  * capture timestamps must be UTC-aware, not in the future beyond a skew, and
    not older than a maximum age.

Nothing here stores, logs or returns pixel data. Errors carry a stable
``reason`` code and never echo image content.
"""

from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

ImageFormat = Literal["jpeg", "png", "webp"]
ValidationReason = Literal[
    "empty",
    "too_large",
    "unsupported_format",
    "mime_mismatch",
    "corrupt",
    "dimensions_missing",
    "dimensions_too_large",
    "dimensions_too_small",
    "too_many_pixels",
    "timestamp_naive",
    "timestamp_in_future",
    "timestamp_too_old",
]

MIME_BY_FORMAT: dict[ImageFormat, str] = {
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}


class ImageValidationError(ValueError):
    """Rejected frame. ``reason`` is a stable code; the message has no content."""

    def __init__(self, reason: ValidationReason, message: str) -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class ImageLimits:
    max_bytes: int = 4 * 1024 * 1024
    max_width: int = 4096
    max_height: int = 4096
    max_pixels: int = 12_000_000
    min_side: int = 16
    allowed_formats: frozenset[str] = frozenset({"jpeg", "png", "webp"})
    max_future_skew: timedelta = timedelta(seconds=5)
    max_age: timedelta = timedelta(minutes=5)

    def __post_init__(self) -> None:
        if min(self.max_bytes, self.max_width, self.max_height, self.max_pixels, self.min_side) < 1:
            raise ValueError("image limits must be positive")


@dataclass(frozen=True)
class ValidatedImage:
    format: ImageFormat
    mime_type: str
    byte_size: int
    width: int
    height: int
    exif_orientation: int  # 1..8 (1 = upright); 1 when absent
    sha256: str  # for de-duplication only; never a substitute for consent

    @property
    def display_size(self) -> tuple[int, int]:
        """Width/height after applying EXIF orientation (5..8 swap the axes)."""
        if self.exif_orientation in (5, 6, 7, 8):
            return self.height, self.width
        return self.width, self.height


def sniff_format(data: bytes) -> ImageFormat | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def validate_image(
    data: bytes,
    *,
    limits: ImageLimits = ImageLimits(),
    declared_mime: str | None = None,
) -> ValidatedImage:
    if not data:
        raise ImageValidationError("empty", "Image is empty.")
    if len(data) > limits.max_bytes:
        raise ImageValidationError("too_large", "Image exceeds the maximum byte size.")
    fmt = sniff_format(data)
    if fmt is None or fmt not in limits.allowed_formats:
        raise ImageValidationError("unsupported_format", "Unsupported image format.")
    if declared_mime is not None:
        declared = declared_mime.split(";", 1)[0].strip().lower()
        if declared == "image/jpg":
            declared = "image/jpeg"
        if declared != MIME_BY_FORMAT[fmt]:
            raise ImageValidationError("mime_mismatch", "Declared MIME type does not match the image.")

    if fmt == "jpeg":
        width, height, orientation = _parse_jpeg(data)
    elif fmt == "png":
        width, height = _parse_png(data)
        orientation = 1
    else:
        width, height = _parse_webp(data)
        orientation = 1

    if width <= 0 or height <= 0:
        raise ImageValidationError("dimensions_missing", "Image dimensions are missing.")
    if width > limits.max_width or height > limits.max_height:
        raise ImageValidationError("dimensions_too_large", "Image dimensions are too large.")
    if min(width, height) < limits.min_side:
        raise ImageValidationError("dimensions_too_small", "Image dimensions are too small.")
    if width * height > limits.max_pixels:
        raise ImageValidationError("too_many_pixels", "Image has too many pixels.")

    return ValidatedImage(
        format=fmt,
        mime_type=MIME_BY_FORMAT[fmt],
        byte_size=len(data),
        width=width,
        height=height,
        exif_orientation=orientation,
        sha256=hashlib.sha256(data).hexdigest(),
    )


def validate_capture_time(
    captured_at: datetime, *, now: datetime, limits: ImageLimits = ImageLimits()
) -> None:
    if captured_at.tzinfo is None or captured_at.utcoffset() is None:
        raise ImageValidationError("timestamp_naive", "Capture time must include a time zone.")
    if captured_at - now > limits.max_future_skew:
        raise ImageValidationError("timestamp_in_future", "Capture time is in the future.")
    if now - captured_at > limits.max_age:
        raise ImageValidationError("timestamp_too_old", "Capture time is too old.")


# ----- format parsers ------------------------------------------------------------

_SOF_MARKERS = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}


def _corrupt(detail: str = "Image data is corrupt or truncated.") -> ImageValidationError:
    return ImageValidationError("corrupt", detail)


def _parse_jpeg(data: bytes) -> tuple[int, int, int]:
    if not data.rstrip(b"\x00").endswith(b"\xff\xd9"):
        raise _corrupt()
    pos, size = 2, len(data)
    width = height = 0
    orientation = 1
    while pos < size:
        # Skip fill bytes; every segment starts with 0xFF.
        if data[pos] != 0xFF:
            raise _corrupt()
        while pos < size and data[pos] == 0xFF:
            pos += 1
        if pos >= size:
            raise _corrupt()
        marker = data[pos]
        pos += 1
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            continue  # standalone markers
        if marker == 0xD9:
            break
        if pos + 2 > size:
            raise _corrupt()
        (length,) = struct.unpack(">H", data[pos : pos + 2])
        if length < 2 or pos + length > size:
            raise _corrupt()
        segment = data[pos + 2 : pos + length]
        if marker in _SOF_MARKERS:
            if len(segment) < 5:
                raise _corrupt()
            height, width = struct.unpack(">HH", segment[1:5])
        elif marker == 0xE1 and segment.startswith(b"Exif\x00\x00"):
            orientation = _exif_orientation(segment[6:])
        if marker == 0xDA:  # start of scan: header parsing ends here
            break
        pos += length
    if width == 0 or height == 0:
        raise ImageValidationError("dimensions_missing", "JPEG frame header is missing.")
    return width, height, orientation


def _exif_orientation(tiff: bytes) -> int:
    """Orientation tag (0x0112) from IFD0; 1 when absent or unreadable."""
    if len(tiff) < 8:
        return 1
    order = tiff[:2]
    if order == b"II":
        endian = "<"
    elif order == b"MM":
        endian = ">"
    else:
        return 1
    try:
        (ifd_offset,) = struct.unpack(endian + "I", tiff[4:8])
        (count,) = struct.unpack(endian + "H", tiff[ifd_offset : ifd_offset + 2])
        for index in range(min(count, 512)):
            entry = ifd_offset + 2 + index * 12
            tag, _type, _count = struct.unpack(endian + "HHI", tiff[entry : entry + 8])
            if tag == 0x0112:
                (value,) = struct.unpack(endian + "H", tiff[entry + 8 : entry + 10])
                return value if 1 <= value <= 8 else 1
    except struct.error:
        return 1
    return 1


def _parse_png(data: bytes) -> tuple[int, int]:
    if len(data) < 33 or data[12:16] != b"IHDR":
        raise _corrupt()
    (length,) = struct.unpack(">I", data[8:12])
    if length != 13:
        raise _corrupt()
    ihdr = data[16:29]
    (crc,) = struct.unpack(">I", data[29:33])
    if zlib.crc32(data[12:29]) & 0xFFFFFFFF != crc:
        raise _corrupt()
    if not data.endswith(b"IEND\xaeB`\x82"):
        raise _corrupt()
    width, height = struct.unpack(">II", ihdr[:8])
    return width, height


def _parse_webp(data: bytes) -> tuple[int, int]:
    if len(data) < 30:
        raise _corrupt()
    (riff_size,) = struct.unpack("<I", data[4:8])
    if riff_size + 8 != len(data) and riff_size + 9 != len(data):  # odd-size padding
        raise _corrupt()
    chunk = data[12:16]
    body = data[20:]
    if chunk == b"VP8 ":
        if body[3:6] != b"\x9d\x01\x2a":
            raise _corrupt()
        width, height = struct.unpack("<HH", body[6:10])
        return width & 0x3FFF, height & 0x3FFF
    if chunk == b"VP8L":
        if body[0] != 0x2F:
            raise _corrupt()
        bits = int.from_bytes(body[1:5], "little")
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8X":
        width = int.from_bytes(body[4:7], "little") + 1
        height = int.from_bytes(body[7:10], "little") + 1
        return width, height
    raise _corrupt()
