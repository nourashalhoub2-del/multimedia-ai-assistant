"""SessionStore backend selection (SESSION_STORE_BACKEND)."""

from __future__ import annotations

import logging
from datetime import timedelta

from app.config import Settings
from app.services.sessions.registry import SessionRegistry
from app.services.storage.memory_store import MemoryStore, SessionStore

logger = logging.getLogger(__name__)

POSTGRES_STORE_UNAVAILABLE = (
    "SESSION_STORE_BACKEND=postgres requires DATABASE_URL and SESSION_REGISTRY_BACKEND=postgres "
    "(development/test only until team-approved)."
)


def validate_session_store_backend(settings: Settings) -> None:
    backend = settings.session_store_backend.strip().lower()
    if backend != "postgres":
        return
    if not settings.is_local_environment:
        raise RuntimeError(
            "SESSION_STORE_BACKEND=postgres is only permitted when APP_ENV is "
            "development or test until the PostgreSQL session store is team-approved."
        )
    if not settings.database_url.strip():
        raise RuntimeError(POSTGRES_STORE_UNAVAILABLE)
    if settings.session_registry_backend != "postgres":
        raise RuntimeError(
            "SESSION_STORE_BACKEND=postgres requires SESSION_REGISTRY_BACKEND=postgres "
            "so assistant_sessions rows exist for session_store_frames foreign keys."
        )


def create_session_store(settings: Settings, *, registry: SessionRegistry) -> SessionStore:
    validate_session_store_backend(settings)
    if settings.session_store_backend.strip().lower() == "memory":
        return MemoryStore(max_frames_per_session=settings.frame_max_stored_per_session)
    from app.services.sessions.postgres_registry import PostgresSessionRegistry

    if not isinstance(registry, PostgresSessionRegistry):
        raise RuntimeError(POSTGRES_STORE_UNAVAILABLE)
    logger.warning(
        "SESSION_STORE_BACKEND=postgres: frame/Q&A history uses DATABASE_URL "
        "(development/test only until approved)."
    )
    return registry.build_session_store(max_frames_per_session=settings.frame_max_stored_per_session,
        retention=timedelta(seconds=settings.visual_memory_retention_seconds))
