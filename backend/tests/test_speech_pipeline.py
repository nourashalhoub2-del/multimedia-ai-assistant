"""Speech pipeline tests with FAKE STT/TTS (no models, no microphone).

WAV fixtures are generated in-process (silence/tone). These tests prove
validation, consent, timeout, cancellation and fallback behaviour only.
"""

from __future__ import annotations

import io
import struct
import threading
import time
import wave
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.schemas.evidence import Uncertainty
from app.schemas.questions import QuestionCreate, QuestionResponse
from app.schemas.sessions import ConsentRecord
from app.services.speech.audio import AudioLimits, AudioValidationError, validate_wav
from app.services.speech.orchestrator import (
    MicrophoneConsentRequired,
    SpeechCancelled,
    SpeechTimeout,
    VoiceQuestionOrchestrator,
)
from app.services.speech.providers import (
    EmptySpeech,
    FasterWhisperStt,
    SpeechUnavailable,
    SynthesizedSpeech,
    Transcript,
    UnintelligibleSpeech,
    UnsupportedSpeechLanguage,
    normalize_for_tts,
)

NOW = datetime(2026, 11, 10, 3, 0, tzinfo=timezone.utc)


def wav(seconds: float = 1.0, rate: int = 16000, channels: int = 1, width: int = 2) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(b"\x00" * int(seconds * rate) * channels * width)
    return buffer.getvalue()


def consent(mic: bool = True) -> ConsentRecord:
    return ConsentRecord(policy_version="t", camera=True, microphone=mic, recorded_at=NOW)


# ----- audio validation -----------------------------------------------------------------


def test_valid_wav() -> None:
    audio = validate_wav(wav(2.0))
    assert (audio.sample_rate, audio.channels, round(audio.duration_seconds, 2)) == (16000, 1, 2.0)


@pytest.mark.parametrize(
    ("data", "reason", "limits"),
    [
        (b"", "empty", AudioLimits()),
        (b"OggS" + b"\x00" * 100, "unsupported_format", AudioLimits()),
        (wav(1.0, rate=8000), "bad_sample_rate", AudioLimits()),
        (wav(1.0, width=1), "bad_sample_width", AudioLimits()),
        (wav(1.0, channels=3), "bad_channels", AudioLimits()),
        (wav(5.0), "too_long", AudioLimits(max_seconds=2)),
        (wav(0.1), "too_short", AudioLimits()),
        (wav(10.0), "too_large", AudioLimits(max_bytes=1000)),
        (wav(1.0)[:-500], "corrupt", AudioLimits()),
    ],
    # Short ids: pytest exports the test id in an env var (32767-char limit on Windows).
    ids=["empty", "ogg", "8khz", "8bit", "3ch", "too-long", "too-short", "too-large", "truncated"],
)
def test_invalid_audio_is_rejected(data: bytes, reason: str, limits: AudioLimits) -> None:
    with pytest.raises(AudioValidationError) as exc:
        validate_wav(data, limits=limits)
    assert exc.value.reason == reason


def test_tts_normalisation() -> None:
    assert normalize_for_tts("**EXIT**\x00 <b>sign</b>\n", max_chars=100) == "EXIT b sign /b"
    long = "First sentence. " + "word " * 200
    assert normalize_for_tts(long, max_chars=100) == "First sentence."
    assert normalize_for_tts("مخرج الطوارئ", max_chars=50) == "مخرج الطوارئ"


# ----- orchestration -----------------------------------------------------------------


class FakeStt:
    name, languages = "fake-stt", frozenset({"en", "ar"})

    def __init__(self, transcript: Transcript | None = None, delay: float = 0.0, error: Exception | None = None):
        self.transcript = transcript or Transcript("what is in front of me", "en", 0.9)
        self.delay, self.error, self.calls = delay, error, 0

    def transcribe(self, audio, language):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return self.transcript


class FakeTts:
    name = "fake-tts"

    def __init__(self, delay: float = 0.0, error: Exception | None = None):
        self.delay, self.error, self.spoken = delay, error, []

    def voices(self):
        return {"en": "en-test", "ar": "ar-test"}

    def synthesize(self, text, language, *, rate):
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        self.spoken.append((text, language, rate))
        return SynthesizedSpeech(wav=wav(0.5, rate=22050), language=language, voice=self.voices()[language], sample_rate=22050, characters=len(text))


class FakeQuestions:
    def __init__(self):
        self.asked: list[QuestionCreate] = []

    def __call__(self, body: QuestionCreate) -> QuestionResponse:
        self.asked.append(body)
        return QuestionResponse(
            answer_id=uuid4(), session_id=body.session_id, question_text=body.question_text,
            answer_text="I can see a door.", language=body.language,
            uncertainty=Uncertainty(level="low", message="ok"), evidence_refs=[], created_at=NOW,
        )


def orchestrator(stt=None, tts="default", questions=None, **kwargs) -> tuple[VoiceQuestionOrchestrator, FakeQuestions]:
    questions = questions or FakeQuestions()
    return (
        VoiceQuestionOrchestrator(
            stt=stt or FakeStt(),
            tts=FakeTts() if tts == "default" else tts,
            answer_question=questions,
            **kwargs,
        ),
        questions,
    )


def ask(orch, **overrides):
    args = dict(session_id=uuid4(), consent=consent(), session_active=True, audio_wav=wav(), language="en")
    args.update(overrides)
    return orch.ask(**args)


def test_full_voice_round_trip() -> None:
    tts = FakeTts()
    orch, questions = orchestrator(tts=tts)
    result = ask(orch, speech_rate=5.0)
    assert result.transcript == "what is in front of me"
    assert questions.asked[0].question_text == "what is in front of me"
    assert result.speech.voice == "en-test" and tts.spoken[0][2] == 2.0  # rate clamped
    assert result.speech_error is None


@pytest.mark.parametrize("overrides", [dict(consent=consent(mic=False)), dict(session_active=False)])
def test_no_microphone_consent_means_audio_is_never_parsed(overrides) -> None:
    stt = FakeStt()
    orch, _ = orchestrator(stt=stt)
    with pytest.raises(MicrophoneConsentRequired):
        ask(orch, audio_wav=b"garbage", **overrides)
    assert stt.calls == 0


def test_unsupported_language() -> None:
    orch, _ = orchestrator()
    with pytest.raises(UnsupportedSpeechLanguage):
        ask(orch, language="fr")


@pytest.mark.parametrize(
    ("transcript", "error"),
    [
        (Transcript("   ", "en", 0.9), EmptySpeech),
        (Transcript("mumble", "en", 0.1), UnintelligibleSpeech),
        (Transcript("ما هذا", "ar", 0.9), UnsupportedSpeechLanguage),  # wrong language
    ],
)
def test_bad_transcripts_never_reach_the_question_service(transcript, error) -> None:
    orch, questions = orchestrator(stt=FakeStt(transcript))
    with pytest.raises(error):
        ask(orch)
    assert questions.asked == []


def test_stt_timeout_and_unavailable() -> None:
    orch, questions = orchestrator(stt=FakeStt(delay=0.5), stt_timeout_seconds=0.05)
    with pytest.raises(SpeechTimeout):
        ask(orch)
    orch, _ = orchestrator(stt=FakeStt(error=SpeechUnavailable("x")))
    with pytest.raises(SpeechUnavailable):
        ask(orch)
    assert questions.asked == []


@pytest.mark.parametrize(
    ("tts", "code"),
    [(None, "tts_unavailable"), (FakeTts(error=SpeechUnavailable("x")), "tts_unavailable"),
     (FakeTts(error=RuntimeError("boom")), "tts_failed"), (FakeTts(delay=0.5), "tts_timeout")],
)
def test_tts_failure_still_returns_the_text_answer(tts, code) -> None:
    orch, _ = orchestrator(tts=tts, tts_timeout_seconds=0.05)
    result = ask(orch)
    assert result.answer.answer_text == "I can see a door." and result.speech is None
    assert result.speech_error == code


def test_cancellation_stops_before_answering() -> None:
    cancel = threading.Event()
    stt = FakeStt()
    original = stt.transcribe

    def transcribe_then_cancel(audio, language):
        cancel.set()
        return original(audio, language)

    stt.transcribe = transcribe_then_cancel
    orch, questions = orchestrator(stt=stt)
    with pytest.raises(SpeechCancelled):
        ask(orch, cancel=cancel)
    assert questions.asked == []


def test_arabic_transcription_can_use_english_answer_language() -> None:
    orch, questions = orchestrator(stt=FakeStt(Transcript("ماذا أمامي", "ar", 0.8)))
    result = ask(orch, language="ar", answer_language="en")
    assert questions.asked[0].language == "en"
    assert result.answer.language == "en"
    assert result.speech is not None and result.speech.voice == "en-test"


def test_real_stt_adapter_refuses_missing_model(tmp_path) -> None:
    with pytest.raises(SpeechUnavailable):
        FasterWhisperStt("small")  # model name would download: refused
    with pytest.raises(SpeechUnavailable):
        FasterWhisperStt(str(tmp_path / "missing"))


def test_wav_fixture_header_is_standard() -> None:
    data = wav()
    assert data[:4] == b"RIFF" and struct.unpack("<I", data[4:8])[0] == len(data) - 8
