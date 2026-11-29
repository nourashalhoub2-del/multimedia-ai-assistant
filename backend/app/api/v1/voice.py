"""POST /api/v1/sessions/{session_id}/voice-questions — spoken question -> answer (+ speech).

MOUNTED ONLY when VOICE_QUESTIONS_ENABLED=true (development/test, enforced auth).
No mobile client sends audio: the Android app has no microphone permission.

Request: owner bearer credential; body = 16-bit PCM WAV (``audio/wav``),
<= 2 MiB / 30 s; query ``language`` (en|ar STT), ``answer_language`` (en|ar,
default en), ``speak`` (default true), ``rate``.
Microphone consent is checked BEFORE the body is read and again between stages.
Audio in and out lives in memory only: never stored or logged. Synthesized
speech is returned inline (base64 WAV, bounded); the text answer is always
returned, even when speech fails.
"""

from __future__ import annotations

import base64
import logging
import threading
import time
from app.core.datetime_utils import utc_now
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.api.auth import PrincipalDep, authorize_session
from app.api.deps import get_question_service, get_session_registry, get_speech_runtime
from app.config import Settings, get_settings
from app.core.exceptions import (
    ForbiddenError,
    FrameRejectedError,
    ServiceUnavailableError,
    TooManyRequestsError,
)
from app.services.questions.answer_language_policy import ensure_answer_language_allowed
from app.schemas.questions import QuestionResponse
from app.services.questions.question_service import QuestionService
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import SessionRegistry
from app.services.speech.audio import AudioValidationError
from app.services.speech.orchestrator import (
    MicrophoneConsentRequired,
    SpeechCancelled,
    SpeechTimeout,
    VoiceQuestionOrchestrator,
)
from app.services.speech.providers import EmptySpeech, SpeechUnavailable, UnintelligibleSpeech, UnsupportedSpeechLanguage
from app.services.speech.runtime import SpeechRuntime

logger = logging.getLogger(__name__)
router = APIRouter(tags=["voice"])

_AUDIO_TYPES = frozenset({"audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"})
_MAX_AUDIO_BYTES = 2 * 1024 * 1024


class SpeechOutput(BaseModel):
    format: Literal["audio/wav"] = "audio/wav"
    voice: str
    language: str
    sample_rate: int
    duration_seconds: float | None
    bytes: int
    audio_base64: str


class VoiceAnswerResponse(BaseModel):
    transcript: str
    transcript_confidence: float | None
    answer: QuestionResponse
    spoken_text: str | None
    speech: SpeechOutput | None
    speech_error: str | None


class _Limits:
    """Process-wide voice limits (one instance per app via the runtime)."""

    def __init__(self, settings: Settings) -> None:
        self.slots = threading.BoundedSemaphore(settings.voice_max_concurrent)
        self.rate = SlidingWindowRateLimiter(max_requests=settings.voice_rate_limit_per_minute, window_seconds=60)


_LIMITS: dict[int, _Limits] = {}


def _limits_for(runtime: SpeechRuntime, settings: Settings) -> _Limits:
    key = id(runtime)
    if key not in _LIMITS:
        _LIMITS[key] = _Limits(settings)
    return _LIMITS[key]


async def _read_audio(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > _MAX_AUDIO_BYTES:
        raise FrameRejectedError("Audio exceeds the maximum size.", status_code=413, error="audio_too_large")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > _MAX_AUDIO_BYTES:
            raise FrameRejectedError("Audio exceeds the maximum size.", status_code=413, error="audio_too_large")
    if not data:
        raise FrameRejectedError("Audio body is empty.", status_code=422, error="audio_empty")
    return bytes(data)


@router.post(
    "/sessions/{session_id}/voice-questions",
    response_model=VoiceAnswerResponse,
    summary="Ask a spoken question (dev/test only, disabled by default)",
)
async def voice_question(
    session_id: UUID,
    request: Request,
    principal: PrincipalDep,
    registry: Annotated[SessionRegistry, Depends(get_session_registry)],
    service: Annotated[QuestionService, Depends(get_question_service)],
    runtime: Annotated[SpeechRuntime, Depends(get_speech_runtime)],
    settings: Annotated[Settings, Depends(get_settings)],
    language: Literal["en", "ar"] = "en",
    answer_language: Literal["en", "ar"] = "en",
    speak: bool = True,
    rate: Annotated[float, Query(ge=0.5, le=2.0)] = 1.0,
) -> VoiceAnswerResponse:
    request_started, received_at = time.perf_counter(), utc_now()
    authorize_session(principal, session_id, ("owner",))
    ensure_answer_language_allowed(settings, answer_language)
    session = registry.get_session(session_id)
    if session.status != "active" or not session.consent.microphone:
        raise ForbiddenError("Microphone consent is required for voice questions.", error="consent_required")
    ctype = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if ctype not in _AUDIO_TYPES:
        raise FrameRejectedError("Content-Type must be audio/wav.", status_code=415, error="unsupported_media_type")

    limits = _limits_for(runtime, settings)
    decision = limits.rate.check(str(session_id))
    if not decision.allowed:
        raise TooManyRequestsError("Too many voice questions.", retry_after_seconds=decision.retry_after_seconds,
                                   error="voice_rate_limited")
    if not limits.slots.acquire(blocking=False):
        raise ServiceUnavailableError("Voice processing is at capacity.", error="voice_backpressure", retry_after_seconds=1)

    def still_consented() -> bool:
        try:
            current = registry.get_session(session_id)
        except Exception:  # noqa: BLE001
            return False
        return current.status == "active" and current.consent.microphone

    try:
        stt, tts = await run_in_threadpool(runtime.providers)
        if stt is None:
            raise ServiceUnavailableError("Speech recognition is not available.", error="stt_unavailable")
        audio = await _read_audio(request)
        orchestrator = VoiceQuestionOrchestrator(
            stt=stt, tts=tts if speak else None, answer_question=service.answer_question,
            stt_timeout_seconds=settings.stt_timeout_seconds, tts_timeout_seconds=settings.tts_timeout_seconds,
            request_received_at=received_at, request_started_at=request_started,
        )
        result = await run_in_threadpool(
            orchestrator.ask, session_id=session_id, consent=session.consent, session_active=True,
            audio_wav=audio,
            language=language,
            answer_language=answer_language,
            speech_rate=rate,
            still_consented=still_consented,
            speak=speak,
        )
    except AudioValidationError as exc:
        raise FrameRejectedError(str(exc), status_code=422, error=f"audio_{exc.reason}") from exc
    except MicrophoneConsentRequired as exc:
        raise ForbiddenError(str(exc), error="consent_withdrawn") from exc
    except EmptySpeech as exc:
        raise FrameRejectedError("No speech was detected.", status_code=422, error="empty_speech") from exc
    except UnintelligibleSpeech as exc:
        raise FrameRejectedError("Speech could not be recognised reliably.", status_code=422,
                                 error="unintelligible_speech") from exc
    except UnsupportedSpeechLanguage as exc:
        raise FrameRejectedError("Speech language does not match.", status_code=422, error="language_mismatch") from exc
    except SpeechTimeout as exc:
        raise ServiceUnavailableError("Speech recognition timed out.", error="stt_timeout", retry_after_seconds=1) from exc
    except (SpeechUnavailable, SpeechCancelled) as exc:
        raise ServiceUnavailableError("Speech recognition is not available.", error="stt_unavailable") from exc
    finally:
        limits.slots.release()
        if "audio" in locals():
            del audio
    logger.info("voice question: speech_error=%s", result.speech_error or "-")

    speech = None
    if result.speech is not None:
        speech = SpeechOutput(
            voice=result.speech.voice, language=result.speech.language, sample_rate=result.speech.sample_rate,
            duration_seconds=result.speech_duration_seconds, bytes=len(result.speech.wav),
            audio_base64=base64.b64encode(result.speech.wav).decode("ascii"),
        )
    return VoiceAnswerResponse(
        transcript=result.transcript, transcript_confidence=result.transcript_confidence, answer=result.answer,
        spoken_text=result.spoken_text, speech=speech, speech_error=result.speech_error,
    )
