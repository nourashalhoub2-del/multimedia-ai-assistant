"""Samsung score regressions, not verification of the unavailable phone recordings.

Prepared decoder output is deliberately untrusted: rejection must happen before
it can become a fabricated/translated English question. No retry is enabled in
the absence of an independent audio-language validator.
"""

import logging

import pytest

from app.services.speech.providers import EmptySpeech, FasterWhisperStt, UnsupportedSpeechLanguage
from tests.test_faster_whisper_stt import _DetectingModel, _Seg, _wav_16k
from tests.test_speech_pipeline import ask, orchestrator


def setup_stt(tmp_path, top, english, segments, debug):
    model = _DetectingModel(top, all_probs=[(top[0], top[1]), ("en", english)], segments=segments)
    stt = FasterWhisperStt(str(tmp_path), model_factory=lambda *_: model, speech_language_debug=debug)
    orch, questions = orchestrator(stt=stt, tts=None)
    return model, orch, questions


@pytest.mark.parametrize("debug", [False, True])
@pytest.mark.parametrize("top, english", [
    (("ar", 0.524), 0.248),  # first reported Samsung rejection
    (("ar", 0.890), 0.056),  # second reported Samsung rejection
    (("ar", 0.40), 0.10),   # ambiguous top language, little English evidence
])
@pytest.mark.parametrize("candidate", [
    "Did you see a bottle before?", "Was there a bottle earlier?", "هل رأيت زجاجة؟",
])
def test_rejected_audio_cannot_become_an_english_question(
    tmp_path, caplog, debug, top, english, candidate,
):
    caplog.set_level(logging.INFO, logger="uvicorn.error.speech_language")
    model, orch, questions = setup_stt(tmp_path, top, english, [_Seg(candidate)], debug)
    with pytest.raises(UnsupportedSpeechLanguage):
        ask(orch, audio_wav=_wav_16k(), speak=False)
    assert model.calls == 0
    assert questions.asked == []
    assert candidate not in caplog.text
    if debug:
        assert '"rejection_stage": "audio_language_precheck"' in caplog.text
        assert f'"english_probability": {english}' in caplog.text


@pytest.mark.parametrize("candidate, accepted", [
    ("Did you see a bottle before?", True),
    ("Was there a bottle earlier?", True),
    ("هل رأيت زجاجة؟", False),
])
def test_unrelated_language_guess_lets_the_transcript_decide(tmp_path, candidate, accepted):
    """Round 2 (B1): tiny Whisper mislabels short English questions as another
    language. Only the other app language (Arabic) rejects before decoding; for
    any other guess the English transcript decides, and Arabic script is refused."""
    model, orch, questions = setup_stt(tmp_path, ("fr", 0.95), 0.01, [_Seg(candidate)], False)
    if accepted:
        assert ask(orch, audio_wav=_wav_16k(), speak=False).transcript == candidate
        assert questions.asked[0].question_text == candidate
    else:
        with pytest.raises(UnsupportedSpeechLanguage):
            ask(orch, audio_wav=_wav_16k(), speak=False)
        assert questions.asked == []


@pytest.mark.parametrize("debug", [False, True])
def test_normal_english_path_keeps_observed_success(tmp_path, debug):
    question = "What is in front of me?"
    model, orch, questions = setup_stt(tmp_path, ("en", 0.678), 0.678, [_Seg(question)], debug)
    result = ask(orch, audio_wav=_wav_16k(), speak=False)
    assert result.transcript == question
    assert questions.asked[0].question_text == question
    assert model.calls == 1


@pytest.mark.parametrize("top, english", [(("en", 0.678), 0.678), (("ar", 0.890), 0.056)])
def test_silence_never_reaches_question_service(tmp_path, top, english):
    from tests.test_speech_pipeline import wav

    model, orch, questions = setup_stt(tmp_path, top, english, [], False)
    with pytest.raises((EmptySpeech, UnsupportedSpeechLanguage)):
        ask(orch, audio_wav=wav(), speak=False)
    assert questions.asked == []
    assert model.calls == (1 if top[0] == "en" else 0)


def test_arabic_selected_path_is_unchanged(tmp_path):
    question = "هل رأيت زجاجة؟"
    model, orch, questions = setup_stt(tmp_path, ("ar", 0.890), 0.056, [_Seg(question)], False)
    result = ask(orch, audio_wav=_wav_16k(), language="ar", speak=False)
    assert result.transcript == question
    assert questions.asked[0].question_text == question
    assert model.calls == 1
