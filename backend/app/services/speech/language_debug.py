"""Temporary opt-in metadata only; never retain audio, text or session identifiers."""

import json
import logging
import math
import re
from dataclasses import dataclass

# Reuse the launcher's console handler without changing global logging levels.
logger = logging.getLogger("uvicorn.error.speech_language")


@dataclass
class SpeechLanguageDebug:
    audio_seconds: float
    selected_language: str
    top_language: str | None = None
    top_probability: float | None = None
    english_probability: float | None = None
    returned_language: str | None = None
    rejection_stage: str | None = None

    def emit(self, stage: str | None, reason: str) -> None:
        self.rejection_stage = stage

        def language(value):
            return value if isinstance(value, str) and re.fullmatch(r"[a-z]{2,3}", value) else None

        def probability(value):
            if isinstance(value, (int, float)) and math.isfinite(value) and 0 <= value <= 1:
                return float(value)
            return None

        # Explicit allowlist: do not log this object, Transcript or exceptions.
        logger.info("speech_language_debug %s", json.dumps({
            "audio_seconds": round(self.audio_seconds, 3),
            "selected_language": language(self.selected_language),
            "top_detected_language": language(self.top_language),
            "top_probability": probability(self.top_probability),
            "english_probability": probability(self.english_probability),
            "returned_language": language(self.returned_language),
            "rejection_stage": stage,
            "reason": reason,
        }, allow_nan=False))
