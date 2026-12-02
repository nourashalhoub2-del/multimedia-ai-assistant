"""Pytest fixtures."""

from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

# Before anything builds Settings (importing app.main creates the app):
# never read the developer's repo-root .env or exported behaviour flags.
from app import config as _app_config
from tests.hermetic_env import make_hermetic

make_hermetic(_app_config.Settings, _app_config._REPO_ROOT)

from app.api.deps import get_memory_store, get_session_registry, reset_dependency_caches_for_tests
from app.config import LEGACY_AUTH_ACK_VALUE, get_settings
from app.main import create_app
from app.services.sessions.registry import InMemorySessionRegistry
from app.services.storage.memory_store import MemoryStore
from tests.fixtures.evidence import sample_evidence


class FakeClock:
    """Deterministic, manually advanced UTC clock for expiry tests."""

    def __init__(self) -> None:
        self.now = datetime.now(timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def memory_store() -> MemoryStore:
    return MemoryStore()


@pytest.fixture
def fake_clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def session_registry(fake_clock: FakeClock) -> InMemorySessionRegistry:
    return InMemorySessionRegistry(
        session_ttl_seconds=3600,
        viewer_grant_ttl_seconds=600,
        max_viewer_grants=2,
        clock=fake_clock,
    )


@pytest.fixture(autouse=True)
def _reset_dependency_singletons() -> Generator[None, None, None]:
    """Prevent VLM/settings singleton leakage between tests (Wave 7 regression)."""
    reset_dependency_caches_for_tests()
    yield
    reset_dependency_caches_for_tests()


def _make_client(
    memory_store: MemoryStore, session_registry: InMemorySessionRegistry
) -> Generator[TestClient, None, None]:
    reset_dependency_caches_for_tests()
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    app.dependency_overrides[get_session_registry] = lambda: session_registry
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    reset_dependency_caches_for_tests()


@pytest.fixture
def client(
    memory_store: MemoryStore,
    session_registry: InMemorySessionRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """v0.1 compatibility client: explicit dev-only legacy auth mode.

    The original v0.1 tests exercise unauthenticated request/response shapes for
    questions/frames/history. Legacy mode never issues LiveKit tokens.
    Enforced (default) behaviour is covered by ``secure_client`` tests.
    """
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "legacy")
    monkeypatch.setenv("SESSION_AUTH_LEGACY_ACK", LEGACY_AUTH_ACK_VALUE)
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "false")
    yield from _make_client(memory_store, session_registry)


@pytest.fixture
def secure_client(
    memory_store: MemoryStore,
    session_registry: InMemorySessionRegistry,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """Default production-equivalent mode: session credentials enforced."""
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("VLM_PROVIDER", "mock")
    yield from _make_client(memory_store, session_registry)


@pytest.fixture
def seed_session_frames(memory_store: MemoryStore) -> MemoryStore:
    memory_store.add_frame(sample_evidence())
    return memory_store
