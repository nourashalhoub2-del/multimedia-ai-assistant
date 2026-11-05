"""Pytest fixtures."""

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_memory_store
from app.config import get_settings
from app.main import create_app
from app.services.storage.memory_store import MemoryStore
from tests.fixtures.evidence import sample_evidence


@pytest.fixture
def memory_store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def client(memory_store: MemoryStore) -> Generator[TestClient, None, None]:
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture
def seed_session_frames(memory_store: MemoryStore) -> MemoryStore:
    memory_store.add_frame(sample_evidence())
    return memory_store
