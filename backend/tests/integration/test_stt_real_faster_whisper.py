"""Opt-in real speech tests. Require local assets and never download them."""

from __future__ import annotations

import base64
from functools import wraps
import io
import os
from pathlib import Path
import re
from time import perf_counter
from uuid import UUID
import wave

import pytest
from fastapi.testclient import TestClient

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


@pytest.mark.integration
def test_real_english_voice_question_cites_exit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tasks 33–36 / T11: CPU speech providers around an evidence-grounded answer."""
    if os.environ.get("VOICE_REAL_INTEGRATION") != "1":
        pytest.skip("VOICE_REAL_INTEGRATION=1 not set")
    require_real_stt()

    from app.api.deps import get_memory_store
    from app.config import get_settings
    from app.main import create_app
    from app.services.speech.piper import OUTPUT_LIMITS, PiperTts
    from app.services.speech.providers import FasterWhisperStt
    from tests.fixtures.evidence import sample_pipeline_evidence
    from tests.test_voice_questions import post, start

    def local_file(variable: str) -> Path:
        path = Path(os.environ.get(variable, ""))
        assert path.is_absolute() and path.is_file(), f"Set {variable} to its absolute local file"
        return path

    piper = local_file("PIPER_EXECUTABLE")
    voice = local_file("PIPER_VOICE_EN")
    assert Path(f"{voice}.json").is_file(), "Piper voice config (.onnx.json) is missing"
    checkpoint = Path(os.environ["STT_MODEL_DIR"])
    assert checkpoint.is_absolute() and checkpoint.is_dir()
    for filename in ("model.bin", "config.json", "tokenizer.json"):
        assert (checkpoint / filename).is_file(), f"Local Whisper checkpoint is missing {filename}"
    wav = local_file("VIEWSENSE_REAL_VOICE_QUESTION_WAV").read_bytes()
    audio = validate_wav(wav)
    assert audio.sample_rate == 16000 and audio.channels == 1

    # Time the real provider calls without substituting providers or changing the response.
    timings: dict[str, float] = {}

    def instrument(provider, method_name: str, stage: str) -> None:
        method = getattr(provider, method_name)

        @wraps(method)
        def measured(*args, **kwargs):
            started = perf_counter()
            try:
                return method(*args, **kwargs)
            finally:
                timings[stage] = (perf_counter() - started) * 1000

        monkeypatch.setattr(provider, method_name, measured)

    instrument(FasterWhisperStt, "transcribe", "stt")
    instrument(PiperTts, "synthesize", "tts")
    settings = {
        "APP_ENV": "test",
        "SESSION_AUTH_MODE": "enforced",
        "SESSION_REGISTRY_BACKEND": "memory",
        "SESSION_STORE_BACKEND": "memory",
        "VISUAL_MEMORY_BACKEND": "memory",
        "MEDIA_STREAMING_ENABLED": "false",
        "LIVEKIT_ROOM_CONTROL": "none",
        "LIVEKIT_FRAME_SAMPLER_ENABLED": "false",
        "FRAME_INGESTION_ENABLED": "false",
        "INTERNAL_FRAME_PROCESS_ENABLED": "false",
        "VOICE_QUESTIONS_ENABLED": "true",
        "VLM_PROVIDER": "mock",
        "STT_PROVIDER": "faster_whisper",
        "STT_DEVICE": "cpu",
        "STT_COMPUTE_TYPE": "int8",
        "TTS_PROVIDER": "piper",
        "PIPER_VOICE_AR": "",
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    reference = "What does the sign say?"
    try:
        with TestClient(create_app()) as client:
            sid, auth = start(client, mic=True)
            evidence = sample_pipeline_evidence(session_id=UUID(sid))
            get_memory_store().add_frame(evidence)
            response = post(client, sid, auth, wav, language="en", answer_language="en", speak="true")
            print(f"Voice provider stages (ms): {timings}")
            assert response.status_code == 200, response.text
            body = response.json()
            transcript = body["transcript"]
            print(f"Reference={reference!r} recognized={transcript!r} speech_error={body['speech_error']!r}")
            assert re.findall(r"\w+", transcript.casefold()) == re.findall(r"\w+", reference.casefold())
            answer = body["answer"]
            assert answer["question_text"] == transcript
            assert "EXIT" in answer["answer_text"]
            citation, = answer["evidence_refs"]
            assert UUID(citation["frame_id"]) == evidence.frame_id
            assert citation["ocr_snippets"] == ["EXIT"]
            assert body["speech_error"] is None
            assert "EXIT" in body["spoken_text"]
            speech = body["speech"]
            assert speech is not None
            assert (speech["format"], speech["language"], speech["voice"]) == ("audio/wav", "en", voice.stem)
            output = base64.b64decode(speech["audio_base64"], validate=True)
            decoded = validate_wav(output, limits=OUTPUT_LIMITS)
            assert speech["bytes"] == len(output)
            assert decoded.frames > 0 and any(decoded.pcm)
            assert decoded.sample_rate == speech["sample_rate"]
            assert speech["duration_seconds"] == pytest.approx(decoded.duration_seconds, abs=0.001)
            assert timings["stt"] > 0 and timings["tts"] > 0
            print(f"EXIT frame_id={evidence.frame_id}, WAV={decoded.duration_seconds:.3f}s/{decoded.sample_rate}Hz")
    finally:
        get_settings.cache_clear()
