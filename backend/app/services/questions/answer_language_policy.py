"""Honest multilingual answer policy (roadmap Task 54, contract §1.4).

Arabic STT/TTS may be configured independently; **answer** certification
requires VLM + speech benchmarks (tasks 21, 33, 34, 47).

Draft grounded Arabic can be explicitly enabled for validation without claiming
certification. Certification remains separate from permitted answer languages.
"""

from __future__ import annotations

from app.config import Settings
from app.core.exceptions import UnsupportedLanguageError

_DRAFT_PROVIDERS = frozenset({"grounded", "local_llm", "local_smol"})


def certified_answer_languages(settings: Settings) -> frozenset[str]:
    """Languages permitted for answer generation on every question path."""
    langs: set[str] = {"en"}
    if settings.arabic_answer_certified:
        langs.add("ar")
    return frozenset(langs)


def provider_draft_answer_languages(settings: Settings) -> frozenset[str]:
    """Languages the active VLM may phrase when benchmarks are enabled (not API-default)."""
    key = settings.vlm_provider.strip().lower()
    if key in _DRAFT_PROVIDERS:
        return frozenset({"en", "ar"})
    return frozenset({"en"})


def supported_answer_languages(settings: Settings) -> frozenset[str]:
    """Authoritative gate for ``POST /questions`` and voice answer generation."""
    if settings.arabic_answer_draft_enabled and settings.vlm_provider in {"grounded", "local_smol"}:
        return certified_answer_languages(settings) | {"ar"}
    return certified_answer_languages(settings)

CERTIFIED = "certified"
NOT_CERTIFIED_AR = (
    "not_certified_pending_tasks_21_33_34_47"
)
DRAFT_PROVIDER = "draft_provider_only_not_benchmarked"


def answer_language_certification(settings: Settings) -> dict[str, str]:
    """Per-language certification labels for clients (no secrets)."""
    certified = certified_answer_languages(settings)
    draft = provider_draft_answer_languages(settings)
    out: dict[str, str] = {"en": CERTIFIED}
    if "ar" in certified:
        out["ar"] = CERTIFIED
    elif "ar" in draft:
        out["ar"] = DRAFT_PROVIDER
    else:
        out["ar"] = NOT_CERTIFIED_AR
    return out


def unsupported_language_message(settings: Settings, language: str) -> str:
    certified = certified_answer_languages(settings)
    if language == "ar" and "ar" not in certified:
        provider = settings.vlm_provider.strip().lower()
        if "ar" in provider_draft_answer_languages(settings):
            return (
                "Arabic answer generation is not certified for this deployment "
                f"(VLM_PROVIDER={provider}; ARABIC_ANSWER_CERTIFIED=false). "
                "Speech recognition may still accept Arabic audio; use language 'en' for answers "
                "until tasks 21, 33, 34, and 47 pass."
            )
        return (
            "Arabic answer path is not certified for the current deployment "
            f"(VLM_PROVIDER={provider}). Use language 'en'."
        )
    return (
        f"Language '{language}' is not supported by the current VLM "
        f"({settings.vlm_provider}). "
        "Use language 'en' when Arabic is not certified. French is not supported."
    )


def ensure_answer_language_allowed(settings: Settings, language: str) -> None:
    """Raise ``UnsupportedLanguageError`` when answer language is not certified."""
    if language not in supported_answer_languages(settings):
        raise UnsupportedLanguageError(unsupported_language_message(settings, language))
