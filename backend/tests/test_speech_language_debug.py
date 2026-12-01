"""Opt-in metadata diagnostics must not change decisions or reveal content."""

import json
import logging
from unittest.mock import Mock

import pytest

from app.config import Settings
from app.services.speech.audio import validate_wav
from app.services.speech.language_debug import SpeechLanguageDebug
from app.services.speech.providers import (
    EmptySpeech, FasterWhisperStt, SpeechConfig, UnintelligibleSpeech,
    UnsupportedSpeechLanguage, check_transcript,
)
from app.services.speech.runtime import SpeechRuntime
from tests.test_faster_whisper_stt import _DetectingModel, _Info, _Seg, _wav_16k

PRIVATE = "private transcript vs_credential 11111111-1111-4111-8111-111111111111"
LOGGER = "uvicorn.error.speech_language"
FIELDS = {"audio_seconds", "selected_language", "top_detected_language", "top_probability",
          "english_probability", "returned_language", "rejection_stage", "reason"}


def records(caplog):
    result = [json.loads(r.getMessage().split("speech_language_debug ", 1)[1])
              for r in caplog.records if r.name == LOGGER]
    assert PRIVATE not in caplog.text
    assert "vs_credential" not in caplog.text
    assert all(set(r) == FIELDS for r in result)
    return result


def provider(tmp_path, *, enabled=False, top=("en", 0.9), english=0.9, text=PRIVATE):
    model = _DetectingModel(top, all_probs=[(top[0], top[1]), ("en", english)],
                            segments=[_Seg(text)])
    return FasterWhisperStt(str(tmp_path), model_factory=lambda *_: model,
                           speech_language_debug=enabled), model


def test_disabled_by_default(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    assert Settings(_env_file=None).speech_language_debug is False
    stt, _ = provider(tmp_path)
    transcript = stt.transcribe(validate_wav(_wav_16k()), "en")
    assert transcript.language_debug is None
    assert check_transcript(transcript, expected_language="en", config=SpeechConfig()) == PRIVATE
    assert records(caplog) == []


@pytest.mark.parametrize("enabled", [False, True])
def test_environment_flag_reaches_runtime(monkeypatch, tmp_path, enabled):
    monkeypatch.setenv("SPEECH_LANGUAGE_DEBUG", str(enabled).lower())
    factory = Mock()
    monkeypatch.setattr("app.services.speech.providers.FasterWhisperStt", factory)
    runtime = SpeechRuntime(Settings(_env_file=None, STT_PROVIDER="faster_whisper",
                                     STT_MODEL_DIR=str(tmp_path), TTS_PROVIDER="none"))
    runtime.providers()
    assert factory.call_args.kwargs["speech_language_debug"] is enabled


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("top, english, reason", [
    (("ar", 0.8), 0.1, "other_language_probability"),
    (("ar", 0.4), 0.1, "selected_language_probability"),
])
def test_precheck_rejection_metadata(tmp_path, caplog, enabled, top, english, reason):
    caplog.set_level(logging.INFO, logger=LOGGER)
    stt, model = provider(tmp_path, enabled=enabled, top=top, english=english)
    with pytest.raises(UnsupportedSpeechLanguage):
        stt.transcribe(validate_wav(_wav_16k()), "en")
    assert model.calls == 0
    logs = records(caplog)
    if not enabled:
        assert logs == []
        return
    assert logs == [{"audio_seconds": 0.5, "selected_language": "en",
                     "top_detected_language": top[0], "top_probability": top[1],
                     "english_probability": english, "returned_language": None,
                     "rejection_stage": "audio_language_precheck", "reason": reason}]


@pytest.mark.parametrize("returned, text, confidence, error, reason", [
    ("en", PRIVATE, 0.9, None, "accepted"),
    ("fr", PRIVATE, 0.9, UnsupportedSpeechLanguage, "language_mismatch"),
    ("en", "", 0.9, EmptySpeech, "empty_speech"),
    ("en", PRIVATE, 0.1, UnintelligibleSpeech, "low_confidence"),
])
def test_transcript_validation_metadata(tmp_path, caplog, returned, text, confidence, error, reason):
    from dataclasses import replace

    caplog.set_level(logging.INFO, logger=LOGGER)
    stt, model = provider(tmp_path, enabled=True, text=text)
    original = model.transcribe
    model.transcribe = lambda *args, **kwargs: (original(*args, **kwargs)[0], _Info(returned))
    transcript = replace(stt.transcribe(validate_wav(_wav_16k()), "en"), confidence=confidence)
    if error:
        with pytest.raises(error):
            check_transcript(transcript, expected_language="en", config=SpeechConfig())
    else:
        assert check_transcript(transcript, expected_language="en", config=SpeechConfig()) == text
    completed, final = records(caplog)
    assert completed["reason"] == "transcription_completed"
    assert completed["returned_language"] == returned
    assert final["returned_language"] == returned
    assert final["reason"] == reason
    assert final["rejection_stage"] == ("transcript_validation" if error else None)


def test_exception_message_and_malformed_language_not_logged(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    stt, model = provider(tmp_path, enabled=True)
    model.transcribe = Mock(side_effect=RuntimeError(PRIVATE))
    with pytest.raises(RuntimeError):
        stt.transcribe(validate_wav(_wav_16k()), "en")
    assert records(caplog)[0]["reason"] == "transcription_failed"
    SpeechLanguageDebug(1, PRIVATE, top_language=PRIVATE, returned_language=PRIVATE,
                        top_probability=float("nan"), english_probability=PRIVATE).emit(None, "accepted")
    final = records(caplog)[-1]
    assert all(final[key] is None for key in ("selected_language", "top_detected_language",
                                            "returned_language", "top_probability", "english_probability"))


def test_english_probability_is_not_selected_language_probability(tmp_path, caplog):
    caplog.set_level(logging.INFO, logger=LOGGER)
    stt, _ = provider(tmp_path, enabled=True, top=("ar", 0.8), english=0.1)
    stt.transcribe(validate_wav(_wav_16k()), "ar")
    log, = records(caplog)
    assert log["selected_language"] == "ar"
    assert log["top_probability"] == 0.8
    assert log["english_probability"] == 0.1
