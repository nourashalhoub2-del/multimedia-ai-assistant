"""Session registry backend selection (SESSION_REGISTRY_BACKEND)."""

from __future__ import annotations

import logging

from app.config import Settings
from app.services.sessions.registry import InMemorySessionRegistry, SessionRegistry

logger = logging.getLogger(__name__)

POSTGRES_UNAVAILABLE_MESSAGE = (
    "SESSION_REGISTRY_BACKEND=postgres requires DATABASE_URL and APP_ENV development or test "
    "(PostgreSQL session registry; not enabled for production until team-approved)."
)


def validate_persistence_backends(settings: Settings) -> None:
    """PostgreSQL adapters require matching session rows in assistant_sessions."""
    if (
        settings.visual_memory_backend.strip().lower() == "postgres"
        and settings.session_registry_backend != "postgres"
    ):
        raise RuntimeError(
            "VISUAL_MEMORY_BACKEND=postgres requires SESSION_REGISTRY_BACKEND=postgres "
            "so assistant_sessions rows exist for visual_observations foreign keys."
        )
    if (
        settings.session_store_backend.strip().lower() == "postgres"
        and settings.session_registry_backend != "postgres"
    ):
        raise RuntimeError(
            "SESSION_STORE_BACKEND=postgres requires SESSION_REGISTRY_BACKEND=postgres "
            "so assistant_sessions rows exist for session_store_frames foreign keys."
        )


def validate_registry_backend(settings: Settings) -> None:
    """Fail closed at startup for backends that are not permitted."""
    if settings.session_registry_backend != "postgres":
        return
    if not settings.is_local_environment:
        raise RuntimeError(
            "SESSION_REGISTRY_BACKEND=postgres is only permitted when APP_ENV is "
            "development or test until the PostgreSQL registry is team-approved."
        )
    if not settings.database_url.strip():
        raise RuntimeError(POSTGRES_UNAVAILABLE_MESSAGE)


def create_session_registry(settings: Settings) -> SessionRegistry:
    validate_registry_backend(settings)
    validate_persistence_backends(settings)
    if settings.session_registry_backend == "memory":
        return InMemorySessionRegistry(
            session_ttl_seconds=settings.session_ttl_seconds,
            viewer_grant_ttl_seconds=settings.viewer_grant_ttl_seconds,
            max_viewer_grants=settings.max_viewer_grants_per_session,
            max_active_sessions=settings.max_active_sessions,
            max_stored_sessions=settings.max_stored_sessions,
            max_audit_events=settings.max_audit_events,
        )
    from app.db.psycopg_adapter import connect_sql
    from app.services.sessions.postgres_registry import PostgresSessionRegistry

    adapter, conn = connect_sql(settings.database_url.strip())
    # Reads must not leave a transaction open and turn subsequent evidence
    # writes into uncommitted savepoints. Explicit adapter transactions still
    # make multi-statement writes atomic.
    conn.autocommit = True
    logger.warning(
        "SESSION_REGISTRY_BACKEND=postgres: session metadata uses DATABASE_URL "
        "(development/test only until approved)."
    )
    return PostgresSessionRegistry(
        adapter,
        conn,
        session_ttl_seconds=settings.session_ttl_seconds,
        viewer_grant_ttl_seconds=settings.viewer_grant_ttl_seconds,
        max_viewer_grants=settings.max_viewer_grants_per_session,
        max_active_sessions=settings.max_active_sessions,
        max_stored_sessions=settings.max_stored_sessions,
        metadata_retention_seconds=settings.session_metadata_retention_seconds,
    )
