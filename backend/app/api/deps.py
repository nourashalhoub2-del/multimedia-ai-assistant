"""FastAPI dependencies (store, VLM, services)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from app.config import Settings, get_settings
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore, SessionStore
from app.services.vlm.factory import create_vlm_provider
from app.services.vlm.protocol import VlmProvider

_STORE: MemoryStore | None = None


def init_app_store(store: MemoryStore) -> None:
    """Bind the application-scoped MemoryStore (called from lifespan)."""
    global _STORE
    _STORE = store


def get_memory_store() -> SessionStore:
    if _STORE is None:
        raise RuntimeError("MemoryStore is not initialized")
    return _STORE


def get_vlm_provider(settings: Annotated[Settings, Depends(get_settings)]) -> VlmProvider:
    return create_vlm_provider(settings)


def get_question_service(
    store: Annotated[SessionStore, Depends(get_memory_store)],
    vlm: Annotated[VlmProvider, Depends(get_vlm_provider)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> QuestionService:
    return QuestionService(store=store, vlm=vlm, settings=settings)


def reset_dependency_caches_for_tests() -> None:
    """Hook for tests that swap settings-dependent singletons (no-op for now)."""
    get_settings.cache_clear()
