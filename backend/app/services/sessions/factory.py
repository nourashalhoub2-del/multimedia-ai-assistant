"""Session registry backend selection (SESSION_REGISTRY_BACKEND)."""

from __future__ import annotations

from app.config import Settings
from app.services.sessions.registry import InMemorySessionRegistry, SessionRegistry

POSTGRES_UNAVAILABLE_MESSAGE = (
    "SESSION_REGISTRY_BACKEND=postgres is not available: the PostgreSQL session "
    "registry is not implemented. It is pending approval of the database driver "
    "(P1) and migration approach (P2), and verification on a real PostgreSQL "
    "instance (docs/session-persistence-retention-plan.md)."
)


def validate_registry_backend(settings: Settings) -> None:
    """Fail closed at startup for backends that are not implemented/verified."""
    if settings.session_registry_backend == "postgres":
        raise RuntimeError(POSTGRES_UNAVAILABLE_MESSAGE)


def create_session_registry(settings: Settings) -> SessionRegistry:
    validate_registry_backend(settings)
    return InMemorySessionRegistry(
        session_ttl_seconds=settings.session_ttl_seconds,
        viewer_grant_ttl_seconds=settings.viewer_grant_ttl_seconds,
        max_viewer_grants=settings.max_viewer_grants_per_session,
        max_active_sessions=settings.max_active_sessions,
        max_stored_sessions=settings.max_stored_sessions,
        max_audit_events=settings.max_audit_events,
    )
