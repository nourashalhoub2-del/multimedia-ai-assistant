"""Real faster-whisper smoke test (opt-in). Requires local weights; never downloads."""

from __future__ import annotations

import io
import wave

import pytest

from app.services.speech.audio import validate_wav
from tests.stt_real_support import build_faster_whisper_stt, require_real_stt


@pytest.fixture(scope="module")
def stt():
    require_real_stt()
    return build_faster_whisper_stt()


def _silence_wav(seconds: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buf.getvalue()


@pytest.mark.integration
def test_real_transcribe_does_not_crash(stt) -> None:
    """Silence may yield empty text; pass criteria is successful CPU inference only."""
    audio = validate_wav(_silence_wav())
    result = stt.transcribe(audio, "en")
    assert isinstance(result.text, str)
    assert result.language in {"en", "ar"}
