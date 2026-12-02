"""Audio input validation (stdlib ``wave``): PCM WAV only, bounded.

Only uncompressed PCM WAV is accepted because it can be validated without a
decoder. Compressed formats (Opus/AAC/MP3) need an approved decoder first.
"""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass
from typing import Literal

AudioReason = Literal[
    "empty", "too_large", "unsupported_format", "corrupt", "bad_sample_rate",
    "bad_channels", "bad_sample_width", "too_long", "too_short",
]


class AudioValidationError(ValueError):
    def __init__(self, reason: AudioReason, message: str) -> None:
        self.reason = reason
        super().__init__(message)


@dataclass(frozen=True)
class AudioLimits:
    max_bytes: int = 2 * 1024 * 1024
    max_seconds: float = 30.0
    min_seconds: float = 0.3
    sample_rates: frozenset[int] = frozenset({16000, 22050, 24000, 44100, 48000})
    max_channels: int = 2


@dataclass(frozen=True)
class ValidatedAudio:
    sample_rate: int
    channels: int
    sample_width: int
    frames: int
    pcm: bytes  # in memory only; never persisted

    @property
    def duration_seconds(self) -> float:
        return self.frames / self.sample_rate


def validate_wav(data: bytes, *, limits: AudioLimits = AudioLimits()) -> ValidatedAudio:
    if not data:
        raise AudioValidationError("empty", "Audio is empty.")
    if len(data) > limits.max_bytes:
        raise AudioValidationError("too_large", "Audio exceeds the maximum size.")
    if not (data[:4] == b"RIFF" and data[8:12] == b"WAVE"):
        raise AudioValidationError("unsupported_format", "Only PCM WAV audio is supported.")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            rate, channels, width, frames = (
                wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes(),
            )
            pcm = wav.readframes(frames)
    except (wave.Error, EOFError) as exc:
        raise AudioValidationError("unsupported_format" if "unknown format" in str(exc) else "corrupt", "Audio is not valid PCM WAV.") from exc
    if rate not in limits.sample_rates:
        raise AudioValidationError("bad_sample_rate", "Unsupported sample rate.")
    if not 1 <= channels <= limits.max_channels:
        raise AudioValidationError("bad_channels", "Unsupported channel count.")
    if width != 2:
        raise AudioValidationError("bad_sample_width", "Only 16-bit PCM is supported.")
    if len(pcm) != frames * channels * width:
        raise AudioValidationError("corrupt", "Audio data is truncated.")
    duration = frames / rate
    if duration > limits.max_seconds:
        raise AudioValidationError("too_long", "Audio is too long.")
    if duration < limits.min_seconds:
        raise AudioValidationError("too_short", "Audio is too short.")
    return ValidatedAudio(rate, channels, width, frames, pcm)
