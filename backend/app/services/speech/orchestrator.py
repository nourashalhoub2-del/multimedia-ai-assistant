"""Voice question orchestration: audio -> transcript -> grounded answer -> speech.

Consent: requires an ACTIVE session with ``microphone`` consent before audio is
even parsed. Audio, transcripts and synthesized speech are not stored here
(the answer record itself is stored by QuestionService, as for typed questions).
Each model stage has a timeout; a cancel event is checked between stages.
If TTS fails, the text answer is still returned (``speech=None``) so the user
is never left without an answer.
"""

from __future__ import annotations

import concurrent.futures
import logging
import threading
import time
from contextvars import copy_context
from app.services.questions.diagnostics import request_trace, add_time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar
from uuid import UUID

from app.schemas.questions import QuestionCreate, QuestionResponse
from app.schemas.sessions import ConsentRecord
from app.services.speech.audio import AudioLimits, AudioValidationError, validate_wav
from app.services.speech.providers import (
    SPEECH_LANGUAGES,
    SpeechConfig,
    SpeechToText,
    SpeechUnavailable,
    SynthesizedSpeech,
    TextToSpeech,
    UnsupportedSpeechLanguage,
    check_transcript,
    normalize_for_tts,
)

logger = logging.getLogger(__name__)
# Synthesized speech must be valid 16-bit PCM WAV within these bounds.
TTS_OUTPUT_LIMITS = AudioLimits(max_bytes=4 * 1024 * 1024, max_seconds=90.0, min_seconds=0.05)
R = TypeVar("R")


class MicrophoneConsentRequired(PermissionError):
    pass


class SpeechTimeout(TimeoutError):
    pass


class SpeechCancelled(RuntimeError):
    pass


@dataclass(frozen=True)
class VoiceAnswer:
    transcript: str
    answer: QuestionResponse
    speech: SynthesizedSpeech | None
    speech_error: str | None = None
    transcript_confidence: float | None = None
    speech_duration_seconds: float | None = None
    spoken_text: str | None = None


def spoken_answer(answer: QuestionResponse, *, max_chars: int) -> str:
    """What is SPOKEN: the answer, plus the uncertainty message when the answer
    is not low-uncertainty (a listener cannot see the dashboard's badge).
    Plain text, bounded, never cut mid-sentence (``normalize_for_tts``)."""
    text = answer.answer_text.strip()
    message = answer.uncertainty.message.strip()
    if answer.uncertainty.level != "low" and message and message not in text:
        text = f"{text} {message}"
    return normalize_for_tts(text, max_chars=max_chars)


class VoiceQuestionOrchestrator:
    def __init__(
        self,
        *,
        stt: SpeechToText,
        tts: TextToSpeech | None,
        answer_question: Callable[[QuestionCreate], QuestionResponse],
        stt_timeout_seconds: float = 15.0,
        tts_timeout_seconds: float = 10.0,
        audio_limits: AudioLimits = AudioLimits(),
        config: SpeechConfig = SpeechConfig(),
        request_received_at=None,
        request_started_at=None,
    ) -> None:
        self._stt, self._tts, self._answer = stt, tts, answer_question
        self._stt_timeout, self._tts_timeout = stt_timeout_seconds, tts_timeout_seconds
        self._limits, self._config = audio_limits, config
        self._received_at, self._started_at = request_received_at, request_started_at

    def ask(self, **kwargs) -> VoiceAnswer:
        with request_trace(kwargs["session_id"], received_at=self._received_at, started_at=self._started_at):
            return self._ask(**kwargs)

    def _ask(
        self,
        *,
        session_id: UUID,
        consent: ConsentRecord,
        session_active: bool,
        audio_wav: bytes,
        language: str,
        answer_language: str | None = None,
        speech_rate: float = 1.0,
        cancel: threading.Event | None = None,
        still_consented: Callable[[], bool] | None = None,
        speak: bool = True,
    ) -> VoiceAnswer:
        if not session_active or not consent.microphone:
            raise MicrophoneConsentRequired("Microphone consent is required for voice questions.")
        if language not in SPEECH_LANGUAGES or language not in self._stt.languages:
            raise UnsupportedSpeechLanguage(language)
        answer_lang = answer_language or "en"
        if answer_lang not in SPEECH_LANGUAGES:
            raise UnsupportedSpeechLanguage(answer_lang)
        rate = min(self._config.max_rate, max(self._config.min_rate, speech_rate))
        cancel = cancel or threading.Event()

        def check() -> None:
            self._check(cancel)
            if still_consented is not None and not still_consented():
                raise MicrophoneConsentRequired("Microphone consent was withdrawn; the request was discarded.")

        audio = validate_wav(audio_wav, limits=self._limits)
        check()
        started = time.perf_counter()
        try:
            transcript = self._timed(lambda: self._stt.transcribe(audio, language), self._stt_timeout, "transcription")
        finally:
            add_time("transcription_ms", time.perf_counter()-started)
        check_transcript(transcript, expected_language=language, config=self._config)
        # Keep the STT result for display/history; intent normalization is separate.
        text = transcript.text
        check()

        answer = self._answer(
            QuestionCreate(session_id=session_id, question_text=text, language=answer_lang)
        )
        spoken = spoken_answer(answer, max_chars=self._config.max_tts_chars)
        base = dict(transcript_confidence=transcript.confidence, spoken_text=spoken)
        if not speak:
            return VoiceAnswer(text, answer, None, None, **base)
        if self._tts is None:
            return VoiceAnswer(text, answer, None, "tts_unavailable", **base)
        try:
            check()
        except MicrophoneConsentRequired:
            # The answer exists (and was recorded like a typed question); only the
            # audio is withheld once consent is gone.
            return VoiceAnswer(text, answer, None, "consent_withdrawn", **base)
        try:
            speech = self._timed(
                lambda: self._tts.synthesize(spoken, answer_lang, rate=rate),
                self._tts_timeout,
                "synthesis",
            )
        except SpeechTimeout:
            return VoiceAnswer(text, answer, None, "tts_timeout", **base)
        except SpeechUnavailable:
            return VoiceAnswer(text, answer, None, "tts_unavailable", **base)
        except Exception as exc:  # noqa: BLE001 - text answer must still be delivered
            logger.error("speech: synthesis failed: %s", type(exc).__name__)
            return VoiceAnswer(text, answer, None, "tts_failed", **base)
        try:
            produced = validate_wav(speech.wav, limits=TTS_OUTPUT_LIMITS)
        except AudioValidationError:
            logger.warning("speech: synthesized audio rejected (format/limits)")
            return VoiceAnswer(text, answer, None, "tts_invalid_output", **base)
        return VoiceAnswer(text, answer, speech, None, speech_duration_seconds=round(produced.duration_seconds, 3), **base)

    @staticmethod
    def _check(cancel: threading.Event) -> None:
        if cancel.is_set():
            raise SpeechCancelled("Voice request was cancelled.")

    @staticmethod
    def _timed(fn: Callable[[], R], timeout: float, stage: str) -> R:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"speech-{stage}")
        future = pool.submit(copy_context().run, fn)
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            raise SpeechTimeout(f"Speech {stage} timed out.") from exc
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
