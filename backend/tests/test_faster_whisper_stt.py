"""Task 33 — faster-whisper STT adapter (injected model; no downloads)."""

from __future__ import annotations

import io
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest

from app.services.speech.audio import AudioValidationError, validate_wav
from app.services.speech.providers import (
    FasterWhisperStt,
    SpeechUnavailable,
    UnsupportedSpeechLanguage,
)
from app.services.speech.stt_metrics import append_stt_wer_log, word_error_rate


def _wav_16k(seconds: float = 0.5) -> bytes:
    buf = io.BytesIO()
    rate = 16000
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x01" * int(rate * seconds))
    return buf.getvalue()


@dataclass
class _Seg:
    text: str
    no_speech_prob: float = 0.05


@dataclass
class _Info:
    language: str = "en"


class _FakeModel:
    def __init__(self, *, segments: list[_Seg] | None = None, fail: bool = False) -> None:
        self.segments = [_Seg("what is on the sign")] if segments is None else segments
        self.fail = fail
        self.calls = 0
        self.last_options = {}

    def transcribe(self, samples, language: str, **options):
        self.calls += 1
        self.last_options = options
        if self.fail:
            raise RuntimeError("model crashed")
        return iter(self.segments), _Info(language=language)


def test_transcribe_success_with_injected_model(tmp_path: Path) -> None:
    model_dir = tmp_path / "whisper-tiny"
    model_dir.mkdir()
    fake = _FakeModel()
    stt = FasterWhisperStt(
        str(model_dir),
        model_factory=lambda _p, _d, _c: fake,
        model_size="tiny",
    )
    audio = validate_wav(_wav_16k())
    out = stt.transcribe(audio, "en")
    assert out.text == "what is on the sign"
    assert out.language == "en"
    assert out.confidence is not None
    assert stt.model_size == "tiny"
    assert fake.last_options == {
        "condition_on_previous_text": False,
        "vad_filter": True,
        "vad_parameters": {"min_silence_duration_ms": 500, "speech_pad_ms": 200},
        "beam_size": 3,
    }


def test_english_only_checkpoint_refuses_arabic(tmp_path: Path) -> None:
    fake = _FakeModel()
    fake.supported_languages = ["en"]
    stt = FasterWhisperStt(str(tmp_path), model_factory=lambda *_: fake)
    assert stt.languages == frozenset({"en"})
    with pytest.raises(UnsupportedSpeechLanguage):
        stt.transcribe(validate_wav(_wav_16k()), "ar")
    assert fake.calls == 0


@pytest.mark.parametrize("language", ["en", "ar"])
def test_multilingual_checkpoint_preserves_selected_language(tmp_path: Path, language: str) -> None:
    fake = _FakeModel()
    fake.supported_languages = ["en", "ar"]
    stt = FasterWhisperStt(str(tmp_path), model_factory=lambda *_: fake)
    assert stt.transcribe(validate_wav(_wav_16k()), language).language == language


@pytest.mark.parametrize(
    ("segments", "expected"),
    [
        (["What is in front of me?", "What is in front of me?"], "What is in front of me?"),
        (["What is in front of me?", "Is in front of me?"], "What is in front of me?"),
        (["Where is the exit?", "The exit is ahead."], "Where is the exit? The exit is ahead."),
    ],
)
def test_repeated_trailing_sentence_is_dropped(
    tmp_path: Path, segments: list[str], expected: str
) -> None:
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    fake = _FakeModel(segments=[_Seg(text) for text in segments])
    stt = FasterWhisperStt(str(model_dir), model_factory=lambda *_: fake)

    assert stt.transcribe(validate_wav(_wav_16k()), "en").text == expected


def test_transcribe_empty_segments_yields_empty_text(tmp_path: Path) -> None:
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    stt = FasterWhisperStt(str(model_dir), model_factory=lambda *_: _FakeModel(segments=[]))
    out = stt.transcribe(validate_wav(_wav_16k(0.3)), "en")
    assert out.text == ""
    assert out.confidence is None


def test_unsupported_language_before_model(tmp_path: Path) -> None:
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    stt = FasterWhisperStt(str(model_dir), model_factory=lambda *_: _FakeModel())
    with pytest.raises(UnsupportedSpeechLanguage):
        stt.transcribe(validate_wav(_wav_16k()), "fr")


def test_missing_model_directory_refuses() -> None:
    with pytest.raises(SpeechUnavailable, match="absolute local path"):
        FasterWhisperStt("/nonexistent/whisper-model")


def test_relative_model_path_refused(tmp_path: Path) -> None:
    with pytest.raises(SpeechUnavailable):
        FasterWhisperStt("tiny")


def test_non_16khz_audio_refused(tmp_path: Path) -> None:
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    stt = FasterWhisperStt(str(model_dir), model_factory=lambda *_: _FakeModel())
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x00\x00" * 8000)
    with pytest.raises(AudioValidationError, match="sample rate"):
        validate_wav(buf.getvalue())


def test_concurrency_limit_serializes_inference(tmp_path: Path) -> None:
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    fake = _FakeModel()
    stt = FasterWhisperStt(str(model_dir), model_factory=lambda *_: fake, max_concurrent=1)
    audio = validate_wav(_wav_16k())
    stt.transcribe(audio, "en")
    stt.transcribe(audio, "en")
    assert fake.calls == 2


def test_wer_metric_for_arabic_benchmark(tmp_path: Path) -> None:
    ref = "أين المخرج"
    hyp = "أين المخرج"
    assert word_error_rate(reference=ref, hypothesis=hyp) == 0.0
    log = tmp_path / "wer.jsonl"
    append_stt_wer_log(log, model_size="base", language="ar", reference=ref, hypothesis=hyp, audio_seconds=2.0)
    assert log.exists()


def test_model_inference_failure_surfaces(tmp_path: Path) -> None:
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    stt = FasterWhisperStt(str(model_dir), model_factory=lambda *_: _FakeModel(fail=True))
    with pytest.raises(RuntimeError, match="model crashed"):
        stt.transcribe(validate_wav(_wav_16k()), "en")


def test_faster_whisper_import_missing_raises(tmp_path: Path, monkeypatch) -> None:
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):  # noqa: ANN001
        if name == "faster_whisper" or name.startswith("faster_whisper."):
            raise ImportError("mocked missing faster-whisper")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    with pytest.raises(SpeechUnavailable, match="not installed"):
        FasterWhisperStt(str(model_dir))

class _DetectingModel(_FakeModel):
    def __init__(self, detected: tuple[str, float], all_probs=(), **kwargs) -> None:
        super().__init__(**kwargs)
        self.detected = detected
        self.all_probs = list(all_probs)

    def detect_language(self, samples, **options):
        return self.detected[0], self.detected[1], self.all_probs


def _stt_with(model, tmp_path: Path) -> FasterWhisperStt:
    model_dir = tmp_path / "whisper-tiny"
    model_dir.mkdir()
    return FasterWhisperStt(str(model_dir), model_factory=lambda _p, _d, _c: model)


def test_clearly_other_language_is_refused(tmp_path: Path) -> None:
    from app.services.speech.providers import UnsupportedSpeechLanguage

    model = _DetectingModel(("ar", 0.95))
    stt = _stt_with(model, tmp_path)
    with pytest.raises(UnsupportedSpeechLanguage):
        stt.transcribe(validate_wav(_wav_16k()), "en")
    assert model.calls == 0  # never forced into the wrong language


def test_uncertain_language_detection_still_transcribes(tmp_path: Path) -> None:
    model = _DetectingModel(("ar", 0.4))
    stt = _stt_with(model, tmp_path)
    out = stt.transcribe(validate_wav(_wav_16k()), "en")
    assert out.text == "what is on the sign"
    assert out.language == "en"


def test_unsure_other_language_with_low_selected_probability_is_refused(tmp_path: Path) -> None:
    from app.services.speech.providers import UnsupportedSpeechLanguage

    # Lebanese Arabic: tiny Whisper splits between ar/fa/ur, English is almost zero.
    model = _DetectingModel(("ar", 0.35), all_probs=[("ar", 0.35), ("fa", 0.3), ("ur", 0.2), ("en", 0.03)])
    stt = _stt_with(model, tmp_path)
    with pytest.raises(UnsupportedSpeechLanguage):
        stt.transcribe(validate_wav(_wav_16k()), "en")
    assert model.calls == 0


def test_unsure_other_language_with_plausible_selected_language_transcribes(tmp_path: Path) -> None:
    model = _DetectingModel(("ar", 0.4), all_probs=[("ar", 0.4), ("en", 0.35)])
    stt = _stt_with(model, tmp_path)
    assert stt.transcribe(validate_wav(_wav_16k()), "en").text == "what is on the sign"


def test_matching_language_transcribes(tmp_path: Path) -> None:
    model = _DetectingModel(("en", 0.99))
    stt = _stt_with(model, tmp_path)
    assert stt.transcribe(validate_wav(_wav_16k()), "en").text == "what is on the sign"


@pytest.mark.parametrize("question", [
    "Did you see a bottle before?",
    "Was there a bottle earlier?",
])
@pytest.mark.parametrize("detected, probabilities, rejected", [
    (("en", 0.99), [("en", 0.99)], False),
    (("fr", 0.4), [("fr", 0.4), ("en", 0.35)], False),
    # Round 2: a non-Arabic guess never rejects English speech; the English
    # transcript decides (tiny Whisper mislabels short English questions).
    (("fr", 0.8), [("fr", 0.8), ("en", 0.1)], False),
    (("fr", 0.4), [("fr", 0.4), ("en", 0.1)], False),
    (("ar", 0.8), [("ar", 0.8), ("en", 0.1)], True),
    (("ar", 0.3), [("ar", 0.3), ("fa", 0.2), ("en", 0.1)], True),
])
def test_historical_questions_language_gate_before_question_service(
    tmp_path: Path, question, detected, probabilities, rejected,
) -> None:
    """Reproduce gate decisions; injected language scores do not prove phone accuracy."""
    from tests.test_speech_pipeline import ask, orchestrator

    model = _DetectingModel(detected, all_probs=probabilities, segments=[_Seg(question)])
    stt = _stt_with(model, tmp_path)
    orch, questions = orchestrator(stt=stt, tts=None)
    if rejected:
        with pytest.raises(UnsupportedSpeechLanguage):
            ask(orch, audio_wav=_wav_16k(), speak=False)
        assert model.calls == 0  # no transcript exists at this rejection stage
        assert questions.asked == []
    else:
        result = ask(orch, audio_wav=_wav_16k(), speak=False)
        assert result.transcript == question
        assert questions.asked[0].question_text == question
