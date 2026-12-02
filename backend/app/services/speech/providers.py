"""STT/TTS contracts, TTS text normalisation and lazy real adapters (NOT VERIFIED)."""

from __future__ import annotations

import re
import threading
import unicodedata
from difflib import SequenceMatcher
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol
from contextlib import contextmanager

from app.services.speech.audio import ValidatedAudio
from app.services.speech.language_debug import SpeechLanguageDebug
from app.services.inference_gate import heavy_inference

SPEECH_LANGUAGES = frozenset({"en", "ar"})


class SpeechUnavailable(RuntimeError):
    """Speech runtime or local model/voice files are missing."""


class UnsupportedSpeechLanguage(ValueError):
    pass


class EmptySpeech(ValueError):
    """No speech detected."""


class UnintelligibleSpeech(ValueError):
    """Speech detected but not recognised with enough confidence."""


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str
    confidence: float | None  # None when the engine does not report one
    language_debug: SpeechLanguageDebug | None = None


@dataclass(frozen=True)
class SynthesizedSpeech:
    wav: bytes  # in memory; returned to the caller, never stored
    language: str
    voice: str
    sample_rate: int
    characters: int


class SpeechToText(Protocol):
    name: str
    languages: frozenset[str]

    def transcribe(self, audio: ValidatedAudio, language: str) -> Transcript: ...


class TextToSpeech(Protocol):
    name: str

    def voices(self) -> dict[str, str]:
        """language -> voice id."""
        ...

    def synthesize(self, text: str, language: str, *, rate: float) -> SynthesizedSpeech: ...


@dataclass(frozen=True)
class SpeechConfig:
    min_confidence: float = 0.45
    max_tts_chars: int = 600
    min_rate: float = 0.5
    max_rate: float = 2.0


_MARKUP = re.compile(r"[*_`#>|\[\]{}<>]")


def normalize_for_tts(text: str, *, max_chars: int) -> str:
    """Plain speakable text: NFC, no control chars or markup, bounded length."""
    text = unicodedata.normalize("NFC", text)
    text = "".join(" " if unicodedata.category(ch) in ("Cc", "Zl", "Zp") else ch for ch in text)
    text = _MARKUP.sub(" ", text)
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    # Never stop mid-sentence if a sentence ends inside the limit (listeners
    # cannot see where text was cut); otherwise stop at a word boundary.
    cut = text[: max_chars + 1]
    sentence = max(cut.rfind(". "), cut.rfind("؟ "), cut.rfind("? "), cut.rfind("! "))
    if sentence > 0:
        return cut[: sentence + 1].rstrip()
    word = cut.rfind(" ")
    return (cut[:word] if word > 0 else text[:max_chars]).rstrip()


def check_transcript(transcript: Transcript, *, expected_language: str, config: SpeechConfig) -> str:
    def debug(reason: str, stage: str | None = "transcript_validation") -> None:
        if transcript.language_debug is not None:
            transcript.language_debug.emit(stage, reason)

    text = " ".join(transcript.text.split())
    if not text:
        debug("empty_speech")
        raise EmptySpeech("No speech was detected.")
    if transcript.language != expected_language or transcript_script_mismatch(text, expected_language):
        debug("language_mismatch")
        raise UnsupportedSpeechLanguage("Speech language does not match the selected language.")
    if transcript.confidence is not None and transcript.confidence < config.min_confidence:
        debug("low_confidence")
        raise UnintelligibleSpeech("Speech could not be recognised reliably.")
    debug("accepted", None)
    return text


def _require_path(path: str | Path, what: str) -> Path:
    resolved = Path(path).expanduser()
    if not resolved.is_absolute() or not resolved.exists():
        raise SpeechUnavailable(f"{what} must be an existing absolute local path (no downloads)")
    return resolved


WhisperModelFactory = Callable[[str, str, str], object]


def _drop_repeated_trailing_sentence(text: str) -> str:
    """Remove one exact or near-exact sentence repeated at the transcript tail."""
    sentences = [part.strip() for part in re.findall(r"[^.!?؟]+(?:[.!?؟]+|$)", text) if part.strip()]
    if len(sentences) < 2:
        return text.strip()

    def words(value: str) -> list[str]:
        return re.findall(r"\w+", unicodedata.normalize("NFKC", value).casefold())

    previous, trailing = words(sentences[-2]), words(sentences[-1])
    if not previous or not trailing:
        return text.strip()
    exact = previous == trailing
    near = min(len(previous), len(trailing)) >= 4 and SequenceMatcher(
        None, previous, trailing
    ).ratio() >= 0.85
    if exact or near:
        return " ".join(sentences[:-1]).strip()
    return text.strip()


# Whisper language identification: when the user speaks the *other* app language
# (Arabic while the app is in English, or English while it is in Arabic), refuse
# instead of forcing the audio into the wrong language and producing nonsense.
#
# Only the other supported language counts. Tiny Whisper often labels a short,
# clearly English question ("Did you see a laptop?") as Welsh, French or Dutch;
# such guesses never reject English speech: it is transcribed with language="en"
# and only an Arabic-script transcript is refused afterwards.
LANGUAGE_MISMATCH_MIN_PROBABILITY = 0.5
# Also a mismatch when the selected language gets less than this probability while
# the other language family is clearly ahead (Lebanese Arabic splits ar/fa/ur).
SELECTED_LANGUAGE_MAX_PROBABILITY = 0.15
OTHER_FAMILY_MIN_PROBABILITY = 0.25
# Languages Whisper confuses with spoken (Lebanese) Arabic; all use Arabic script.
ARABIC_FAMILY = frozenset({"ar", "fa", "ur", "ps", "sd", "ug", "he", "mt"})
_ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN_LETTER = re.compile(r"[A-Za-zÀ-ɏ]")


def _family(language: str) -> frozenset[str]:
    return ARABIC_FAMILY if language == "ar" else frozenset({language})


def other_language_evident(
    selected: str, top: str, top_probability: float, probabilities: list | tuple | None,
) -> str | None:
    """Reason string when the audio is clearly the other app language, else None."""
    other = ARABIC_FAMILY if selected == "en" else frozenset({"en"})
    mine = _family(selected)
    if probabilities:
        scores: dict[str, float] = {}
        for item in probabilities:
            try:
                code, value = item
                scores[str(code)] = float(value)
            except (TypeError, ValueError):
                continue
        other_p = sum(v for c, v in scores.items() if c in other)
        mine_p = sum(v for c, v in scores.items() if c in mine)
    else:
        other_p = top_probability if top in other else 0.0
        mine_p = top_probability if top in mine else None
    if other_p >= LANGUAGE_MISMATCH_MIN_PROBABILITY:
        return "other_language_probability"
    if (mine_p is not None and mine_p < SELECTED_LANGUAGE_MAX_PROBABILITY
            and other_p >= OTHER_FAMILY_MIN_PROBABILITY):
        return "selected_language_probability"
    return None


def transcript_script_mismatch(text: str, expected_language: str) -> bool:
    """True when the transcript is clearly written in the other language's script.

    English mode: more Arabic letters than Latin ones. Arabic mode: at least four
    letters and 80 % or more of them Latin (one English word such as "laptop"
    inside an Arabic sentence stays accepted).
    """
    arabic = len(_ARABIC_LETTER.findall(text))
    latin = len(_LATIN_LETTER.findall(text))
    if expected_language == "en":
        return arabic > latin
    if expected_language == "ar":
        letters = arabic + latin
        return letters >= 4 and latin / letters >= 0.8
    return False


class FasterWhisperStt:
    """faster-whisper adapter (Task 33). Lazy load via SpeechRuntime; ``local_files_only`` — no downloads."""

    name = "faster-whisper"
    @property
    def languages(self) -> frozenset[str]:
        # English-only checkpoints must never accept an Arabic STT request.
        return SPEECH_LANGUAGES.intersection(
            getattr(self._model, "supported_languages", SPEECH_LANGUAGES)
        )

    def __init__(
        self,
        model_dir: str,
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        model_size: str = "tiny",
        model_factory: WhisperModelFactory | None = None,
        max_concurrent: int = 1,
        speech_language_debug: bool = False,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._language_debug = speech_language_debug
        path = _require_path(model_dir, "Whisper model directory")
        self._infer_lock = threading.BoundedSemaphore(max(1, max_concurrent))
        if model_factory is not None:
            self._model = model_factory(str(path), device, compute_type)
            return
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise SpeechUnavailable("faster-whisper is not installed") from exc
        self._model = WhisperModel(
            str(path),
            device=device,
            compute_type=compute_type,
            local_files_only=True,
        )

    def transcribe(self, audio: ValidatedAudio, language: str) -> Transcript:
        debug = SpeechLanguageDebug(audio.duration_seconds, language) if self._language_debug else None
        try:
            transcript = self._transcribe(audio, language, debug)
        except UnsupportedSpeechLanguage:
            if debug is not None and debug.rejection_stage is None:
                debug.emit("language_precheck", "unsupported_language")
            raise
        except Exception:
            if debug is not None:
                debug.emit("transcription", "transcription_failed")
            raise
        if debug is not None:
            debug.returned_language = transcript.language
            debug.emit(None, "transcription_completed")
        return transcript

    def _transcribe(
        self, audio: ValidatedAudio, language: str, debug: SpeechLanguageDebug | None,
    ) -> Transcript:
        if language not in self.languages:
            raise UnsupportedSpeechLanguage(language)
        try:
            import numpy as np
        except ImportError as exc:
            raise SpeechUnavailable("numpy is not installed") from exc
        samples = np.frombuffer(audio.pcm, dtype="<i2").astype("float32") / 32768.0
        if audio.channels == 2:
            samples = samples.reshape(-1, 2).mean(axis=1)
        if audio.sample_rate != 16000:
            raise SpeechUnavailable("resampling to 16 kHz is not implemented; send 16 kHz audio")
        with self._bounded_inference():
            spoken = self._detect_language(samples, language, debug=debug)
            if spoken is not None:
                spoken_language, probability, all_probabilities = spoken
                if debug is not None:
                    debug.top_language = spoken_language
                    debug.top_probability = probability
                reason = other_language_evident(language, spoken_language, probability, all_probabilities)
                if reason is not None:
                    if debug is not None:
                        debug.emit("audio_language_precheck", reason)
                    raise UnsupportedSpeechLanguage("Speech language does not match the selected language.")
            segments, info = self._model.transcribe(
                samples,
                language=language,
                condition_on_previous_text=False,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 200},
                beam_size=3,
            )
            segments = list(segments)
        text = _drop_repeated_trailing_sentence(" ".join(s.text.strip() for s in segments))
        confidence = None
        if segments:
            confidence = float(sum(min(1.0, max(0.0, 1 - s.no_speech_prob)) for s in segments) / len(segments))
        detected = getattr(info, "language", language) or language
        return Transcript(text=text, language=detected, confidence=confidence, language_debug=debug)

    @contextmanager
    def _bounded_inference(self):
        # A timed-out native call keeps running until it returns. Do not queue
        # new request threads behind that call and retain more audio buffers.
        if not self._infer_lock.acquire(blocking=False):
            raise SpeechUnavailable("stt_busy")
        try:
            with heavy_inference("stt"):
                yield
        finally:
            self._infer_lock.release()

    def _detect_language(
        self, samples: object, selected: str, *, debug: SpeechLanguageDebug | None = None,
    ) -> tuple[str, float, list | None] | None:
        """Return (top language, its probability, all (code, probability) pairs) or None."""
        detect = getattr(self._model, "detect_language", None)
        if not callable(detect):
            return None
        try:
            result = detect(samples, vad_filter=True)
        except Exception:  # noqa: BLE001 - detection is best-effort; transcription still runs
            return None
        if not isinstance(result, tuple) or len(result) < 2:
            return None
        spoken_language, probability = result[0], result[1]
        if debug is not None:
            if spoken_language == "en":
                debug.english_probability = probability
            if len(result) >= 3 and isinstance(result[2], (list, tuple)):
                for entry in result[2]:
                    if isinstance(entry, (list, tuple)) and len(entry) == 2 and entry[0] == "en":
                        debug.english_probability = entry[1]
                        break
        if not isinstance(spoken_language, str):
            return None
        probabilities = None
        if len(result) >= 3 and isinstance(result[2], (list, tuple)) and result[2]:
            probabilities = list(result[2])
        try:
            return spoken_language, float(probability), probabilities
        except (TypeError, ValueError):
            return None
