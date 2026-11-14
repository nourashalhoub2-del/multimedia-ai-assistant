"""Piper TTS readiness and Arabic demo checklist (Task 34). No downloads; path-free output."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.config import Settings

ArabicDemoStatus = Literal["not_configured", "experimental", "certified"]


@dataclass(frozen=True)
class PiperReadiness:
    """Safe for the capabilities endpoint — no file paths or license text."""

    provider: str
    english_configured: bool
    arabic_configured: bool
    arabic_demo_status: ArabicDemoStatus
    checklist: tuple[str, ...]


def _voice_ok(path: str) -> bool:
    if not path.strip():
        return False
    model = Path(path).expanduser()
    return model.is_absolute() and model.is_file() and Path(str(model) + ".json").is_file()


def assess_piper(settings: Settings) -> PiperReadiness | None:
    if settings.tts_provider != "piper":
        return None
    en = _voice_ok(settings.piper_voice_en)
    ar = _voice_ok(settings.piper_voice_ar)
    if ar and settings.piper_ar_voice_certified:
        ar_status: ArabicDemoStatus = "certified"
    elif ar:
        ar_status = "experimental"
    else:
        ar_status = "not_configured"
    checklist: list[str] = []
    if settings.piper_executable.strip():
        exe = Path(settings.piper_executable).expanduser()
        checklist.append("piper_executable_present" if exe.is_absolute() and exe.is_file() else "piper_executable_missing")
    else:
        checklist.append("piper_executable_missing")
    checklist.append("english_voice_present" if en else "english_voice_missing")
    checklist.append("arabic_voice_present" if ar else "arabic_voice_missing")
    if ar:
        checklist.append(
            "arabic_listening_checklist_complete"
            if settings.piper_ar_voice_certified
            else "arabic_listening_checklist_pending"
        )
    if ar and settings.piper_ar_license_acknowledged:
        checklist.append("arabic_license_acknowledged")
    elif ar:
        checklist.append("arabic_license_acknowledgement_pending")
    return PiperReadiness(
        provider="piper",
        english_configured=en,
        arabic_configured=ar,
        arabic_demo_status=ar_status,
        checklist=tuple(checklist),
    )
