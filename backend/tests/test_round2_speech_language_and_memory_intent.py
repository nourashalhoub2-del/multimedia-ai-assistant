"""Round 2 (B1): short English questions are not rejected; memory phrasings route to history."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.services.grounding.intent import classify_with_target, is_history_presence_question
from app.services.speech.audio import validate_wav
from app.services.speech.providers import (
    SpeechConfig,
    Transcript,
    UnsupportedSpeechLanguage,
    check_transcript,
    other_language_evident,
    transcript_script_mismatch,
)
from tests.test_faster_whisper_stt import _DetectingModel, _Seg, _stt_with, _wav_16k

VOCAB = ["laptop", "chair", "bottle", "person", "door", "cup"]


# ----- speech language guard ------------------------------------------------------------

@pytest.mark.parametrize("detected, probabilities", [
    # Observed on the phone: tiny Whisper calls "Did you see a laptop?" Welsh/Dutch.
    (("cy", 0.62), [("cy", 0.62), ("nl", 0.2), ("en", 0.08)]),
    (("nl", 0.9), [("nl", 0.9), ("en", 0.05)]),
    (("en", 0.3), [("en", 0.3), ("de", 0.25), ("ar", 0.1)]),
])
def test_short_english_question_is_transcribed_in_english(tmp_path: Path, detected, probabilities) -> None:
    model = _DetectingModel(detected, all_probs=probabilities, segments=[_Seg("Did you see a laptop?")])
    out = _stt_with(model, tmp_path).transcribe(validate_wav(_wav_16k()), "en")
    assert out.text == "Did you see a laptop?"
    assert out.language == "en"
    assert model.calls == 1
    check_transcript(out, expected_language="en", config=SpeechConfig())


@pytest.mark.parametrize("probabilities", [
    [("ar", 0.9), ("en", 0.02)],
    [("ar", 0.3), ("fa", 0.15), ("ur", 0.1), ("en", 0.05)],
])
def test_arabic_speech_in_english_mode_is_still_refused(tmp_path: Path, probabilities) -> None:
    model = _DetectingModel(probabilities[0], all_probs=probabilities)
    with pytest.raises(UnsupportedSpeechLanguage):
        _stt_with(model, tmp_path).transcribe(validate_wav(_wav_16k()), "en")
    assert model.calls == 0


def test_english_speech_in_arabic_mode_is_refused(tmp_path: Path) -> None:
    model = _DetectingModel(("en", 0.85), all_probs=[("en", 0.85), ("ar", 0.05)])
    with pytest.raises(UnsupportedSpeechLanguage):
        _stt_with(model, tmp_path).transcribe(validate_wav(_wav_16k()), "ar")
    assert model.calls == 0


def test_lebanese_arabic_in_arabic_mode_is_transcribed(tmp_path: Path) -> None:
    # Arabic mode counts the whole Arabic-script family as "mine".
    model = _DetectingModel(("fa", 0.4), all_probs=[("fa", 0.4), ("ar", 0.3), ("en", 0.1)],
                            segments=[_Seg("شفت لابتوب؟")])
    out = _stt_with(model, tmp_path).transcribe(validate_wav(_wav_16k()), "ar")
    assert out.text == "شفت لابتوب؟"


@pytest.mark.parametrize("selected, top, p, probs, expected", [
    ("en", "cy", 0.7, [("cy", 0.7), ("en", 0.05)], None),
    ("en", "ar", 0.6, None, "other_language_probability"),
    ("en", "fr", 0.6, None, None),
    ("ar", "en", 0.7, [("en", 0.7), ("ar", 0.1)], "other_language_probability"),
    ("ar", "fr", 0.7, [("fr", 0.7), ("ar", 0.2)], None),
])
def test_other_language_evident(selected, top, p, probs, expected) -> None:
    assert other_language_evident(selected, top, p, probs) == expected


@pytest.mark.parametrize("text, language, mismatch", [
    ("Did you see a laptop?", "en", False),
    ("did you saw laptop", "en", False),
    ("هل رأيت حاسوبا؟", "en", True),
    ("هل رأيت laptop؟", "ar", False),
    ("Did you see a laptop?", "ar", True),
    ("ok", "ar", False),  # too short to judge
])
def test_transcript_script_mismatch(text, language, mismatch) -> None:
    assert transcript_script_mismatch(text, language) is mismatch


def test_check_transcript_refuses_arabic_script_in_english_mode() -> None:
    with pytest.raises(UnsupportedSpeechLanguage):
        check_transcript(Transcript("هل رأيت حاسوبا", "en", 0.9), expected_language="en", config=SpeechConfig())


# ----- memory ("seen before") intent ------------------------------------------------------

@pytest.mark.parametrize("question", [
    "Did you see a laptop?",
    "Have you seen a laptop?",
    "Did you notice a laptop?",
    "Have you noticed a laptop?",
    "Was there a laptop?",
    "Did you spot a laptop?",
    "Seen a laptop?",
    "Did you saw a laptop?",
    "Do you see a laptop before?",
    "Have you ever seen a laptop?",
])
def test_memory_phrasings_are_history_questions(question) -> None:
    assert classify_with_target(question, VOCAB) == ("history", "laptop")
    assert is_history_presence_question(question)


@pytest.mark.parametrize("question, expected", [
    ("Is there a laptop?", ("find", "laptop")),
    ("Do you see a laptop?", ("find", "laptop")),
    ("Can you see a chair?", ("find", "chair")),
    ("How many chairs?", ("count", "chair")),
    ("What do you see?", ("scene", None)),
])
def test_current_scene_questions_unchanged(question, expected) -> None:
    assert classify_with_target(question, VOCAB) == expected
    assert not is_history_presence_question(question)
