"""Visual memory backend wiring (defaults to in-memory)."""

import pytest

from app.config import Settings
from app.services.memory.factory import validate_visual_memory_backend


def test_postgres_visual_memory_refused_without_database_url() -> None:
    settings = Settings(_env_file=None, APP_ENV="development", VISUAL_MEMORY_BACKEND="postgres")
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        validate_visual_memory_backend(settings)


def test_memory_backend_requires_no_database_url() -> None:
    validate_visual_memory_backend(Settings(_env_file=None, VISUAL_MEMORY_BACKEND="memory"))
