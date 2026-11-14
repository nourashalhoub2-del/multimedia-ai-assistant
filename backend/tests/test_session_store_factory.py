"""SESSION_STORE_BACKEND startup validation."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.services.sessions.factory import validate_persistence_backends
from app.services.storage.factory import (
    POSTGRES_STORE_UNAVAILABLE,
    validate_session_store_backend,
)


def test_postgres_store_refused_without_database_url() -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        SESSION_STORE_BACKEND="postgres",
        SESSION_REGISTRY_BACKEND="postgres",
        DATABASE_URL="",
    )
    with pytest.raises(RuntimeError, match="SESSION_STORE_BACKEND=postgres"):
        validate_session_store_backend(settings)


def test_postgres_store_requires_postgres_registry() -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        SESSION_STORE_BACKEND="postgres",
        SESSION_REGISTRY_BACKEND="memory",
        DATABASE_URL="postgresql://u:p@127.0.0.1:5433/db",
    )
    with pytest.raises(RuntimeError, match="SESSION_REGISTRY_BACKEND=postgres"):
        validate_persistence_backends(settings)


def test_postgres_store_refused_in_production() -> None:
    settings = Settings(
        _env_file=None,
        APP_ENV="production",
        SESSION_STORE_BACKEND="postgres",
        SESSION_REGISTRY_BACKEND="postgres",
        DATABASE_URL="postgresql://u:p@127.0.0.1:5433/db",
    )
    with pytest.raises(RuntimeError, match="development or test"):
        validate_session_store_backend(settings)
