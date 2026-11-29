"""Visual memory backend selection (defaults to in-memory)."""

from __future__ import annotations

import logging
from datetime import timedelta

from app.config import Settings
from app.services.memory.visual_memory import InMemoryVisualMemory, PostgresVisualMemory, VisualMemory

logger = logging.getLogger(__name__)


def validate_visual_memory_backend(settings: Settings) -> None:
    backend = settings.visual_memory_backend.strip().lower()
    if backend == "postgres":
        if not settings.database_url.strip():
            raise RuntimeError(
                "VISUAL_MEMORY_BACKEND=postgres requires DATABASE_URL "
                "(session-scoped visual memory only; default remains memory)."
            )
        if not settings.is_local_environment:
            raise RuntimeError(
                "VISUAL_MEMORY_BACKEND=postgres is only permitted when APP_ENV is "
                "development or test until PostgreSQL visual memory is team-approved."
            )


def create_in_memory_visual_memory(settings: Settings) -> InMemoryVisualMemory:
    return InMemoryVisualMemory(max_frames_per_session=settings.frame_max_stored_per_session)


def create_postgres_visual_memory(settings: Settings) -> tuple[PostgresVisualMemory, object]:
    """Return ``(memory, raw_connection)``; caller closes the connection at shutdown."""
    from app.db.psycopg_adapter import connect_sql

    adapter, conn = connect_sql(settings.database_url.strip())
    conn.autocommit = True
    logger.warning(
        "VISUAL_MEMORY_BACKEND=postgres: visual memory uses DATABASE_URL "
        "(development/test only until approved)."
    )
    return PostgresVisualMemory(adapter, retention=timedelta(seconds=settings.visual_memory_retention_seconds)), conn


def visual_memory_kind(settings: Settings) -> str:
    return settings.visual_memory_backend.strip().lower()
