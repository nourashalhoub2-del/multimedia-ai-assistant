"""STT/TTS contracts, TTS text normalisation and lazy real adapters (NOT VERIFIED)."""

from __future__ import annotations

import re
import threading
import unicodedata
from difflib import SequenceMatcher
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from app.services.speech.audio import ValidatedAudio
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
    text = " ".join(transcript.text.split())
    if not text:
        raise EmptySpeech("No speech was detected.")
    if transcript.language != expected_language:
        raise UnsupportedSpeechLanguage("Speech language does not match the selected language.")
    if transcript.confidence is not None and transcript.confidence < config.min_confidence:
        raise UnintelligibleSpeech("Speech could not be recognised reliably.")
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


class FasterWhisperStt:
    """faster-whisper adapter (Task 33). Lazy load via SpeechRuntime; ``local_files_only`` — no downloads."""

    name = "faster-whisper"
    languages = SPEECH_LANGUAGES

    def __init__(
        self,
        model_dir: str,
        *,
        device: str = "cpu",
        compute_type: str = "int8",
        model_size: str = "tiny",
        model_factory: WhisperModelFactory | None = None,
        max_concurrent: int = 1,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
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
        with self._infer_lock, heavy_inference("stt"):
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
        return Transcript(text=text, language=detected, confidence=confidence)
