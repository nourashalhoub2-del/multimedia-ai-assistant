"""Speech providers from settings: startup validation + lazy, single initialisation.

STT_PROVIDER=none|faster_whisper, TTS_PROVIDER=none|piper. Local files only.
A selected provider with missing files fails startup (fail closed); a provider
whose runtime is missing or fails to load is reported ``unavailable`` with a
path-free reason, and retried at most once per cooldown.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.services.speech.providers import SpeechToText, SpeechUnavailable, TextToSpeech

logger = logging.getLogger(__name__)


class SpeechConfigError(RuntimeError):
    pass


def _check(value: str, var: str, *, directory: bool = False) -> None:
    if not value.strip():
        raise SpeechConfigError(f"{var} is required for the selected speech provider.")
    path = Path(value).expanduser()
    ok = path.is_dir() if directory else path.is_file()
    if not path.is_absolute() or not ok:
        raise SpeechConfigError(f"{var} must be an existing absolute local {'directory' if directory else 'file'}.")


def validate_speech_config(settings: Settings) -> None:
    if settings.stt_provider == "faster_whisper":
        _check(settings.stt_model_dir, "STT_MODEL_DIR", directory=True)
    if settings.tts_provider == "piper":
        _check(settings.piper_executable, "PIPER_EXECUTABLE")
        if not (settings.piper_voice_en or settings.piper_voice_ar):
            raise SpeechConfigError("TTS_PROVIDER=piper needs PIPER_VOICE_EN and/or PIPER_VOICE_AR.")
        for var in ("piper_voice_en", "piper_voice_ar"):
            if getattr(settings, var):
                _check(getattr(settings, var), var.upper())


@dataclass(frozen=True)
class SpeechComponent:
    configured: str
    state: str  # not_configured | not_loaded | ready | unavailable
    reason: str | None = None


class SpeechRuntime:
    def __init__(self, settings: Settings, *, monotonic=time.monotonic, cooldown_seconds: float = 60.0) -> None:
        self._s = settings
        self._lock = threading.Lock()
        self._monotonic = monotonic
        self._cooldown = cooldown_seconds
        self._stt: SpeechToText | None = None
        self._tts: TextToSpeech | None = None
        self._loaded_at: float | None = None
        self._stt_status = SpeechComponent(settings.stt_provider, "not_configured" if settings.stt_provider == "none" else "not_loaded")
        self._tts_status = SpeechComponent(settings.tts_provider, "not_configured" if settings.tts_provider == "none" else "not_loaded")
        self.loads = 0

    def providers(self) -> tuple[SpeechToText | None, TextToSpeech | None]:
        with self._lock:
            now = self._monotonic()
            degraded = "unavailable" in (self._stt_status.state, self._tts_status.state)
            if self._loaded_at is None or (degraded and now - self._loaded_at >= self._cooldown):
                self._load()
                self._loaded_at = now
                self.loads += 1
            return self._stt, self._tts

    def status(self) -> dict[str, SpeechComponent]:
        with self._lock:
            return {"stt": self._stt_status, "tts": self._tts_status}

    def _load(self) -> None:
        s = self._s
        if s.stt_provider == "faster_whisper" and self._stt is None:
            try:
                from app.services.speech.providers import FasterWhisperStt

                self._stt = FasterWhisperStt(
                    s.stt_model_dir,
                    device=s.stt_device,
                    compute_type=s.stt_compute_type,
                    model_size=s.stt_model_size,
                    max_concurrent=s.voice_max_concurrent,
                    speech_language_debug=s.speech_language_debug,
                )
                self._stt_status = SpeechComponent(s.stt_provider, "ready")
            except SpeechUnavailable as exc:
                reason = getattr(exc, "reason", None) or (
                    "runtime_not_installed" if "not installed" in str(exc) else "model_files_missing"
                )
                self._stt_status = SpeechComponent(s.stt_provider, "unavailable", reason)
                logger.error("speech: STT unavailable (%s)", reason)
        if s.tts_provider == "piper" and self._tts is None:
            try:
                from app.services.speech.piper import PiperTts

                voices = {lang: path for lang, path in (("en", s.piper_voice_en), ("ar", s.piper_voice_ar)) if path}
                self._tts = PiperTts(s.piper_executable, voices, timeout_seconds=s.tts_timeout_seconds)
                self._tts_status = SpeechComponent(s.tts_provider, "ready")
            except SpeechUnavailable as exc:
                reason = getattr(exc, "reason", "load_failed")
                self._tts_status = SpeechComponent(s.tts_provider, "unavailable", reason)
                logger.error("speech: TTS unavailable (%s)", reason)
