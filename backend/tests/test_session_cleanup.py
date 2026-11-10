"""Automatic expiration cleanup of in-memory session metadata (never media)."""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError
from app.main import create_app
from app.schemas.sessions import ConsentInput
from app.services.sessions.cleanup import SessionCleanupWorker
from app.services.sessions.registry import InMemorySessionRegistry, PurgeResult
from app.services.storage.memory_store import MemoryStore
from tests.conftest import FakeClock
from tests.fixtures.evidence import sample_evidence

CONSENT = ConsentInput(policy_version="test-v1", camera=True, live_stream=True)
TTL = 600


def _registry(clock: FakeClock) -> InMemorySessionRegistry:
    return InMemorySessionRegistry(
        session_ttl_seconds=TTL, viewer_grant_ttl_seconds=60, max_viewer_grants=1, clock=clock
    )


def _worker(registry, **overrides) -> SessionCleanupWorker:
    kwargs = {"retention_seconds": 0, "interval_seconds": 60, "batch_limit": 100}
    kwargs.update(overrides)
    return SessionCleanupWorker(registry, **kwargs)


# ----- run_once ----------------------------------------------------------------


def test_run_once_purges_only_sessions_past_retention(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock)
    old, old_cred = registry.create_session(CONSENT)
    fake_clock.advance(TTL - 60)
    fresh, fresh_cred = registry.create_session(CONSENT)
    fake_clock.advance(60 + 120)  # old: expired 120 s ago; fresh: active
    worker = _worker(registry, retention_seconds=100)

    result = worker.run_once()
    assert (result.purged_sessions, result.purged_credentials, result.remaining_due) == (1, 1, 0)
    with pytest.raises(UnauthorizedError):
        registry.authenticate(old_cred.access_token)
    assert registry.authenticate(fresh_cred.access_token).session_id == fresh.session_id


def test_run_once_retention_window_keeps_recently_expired(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock)
    session, cred = registry.create_session(CONSENT)
    fake_clock.advance(TTL + 10)
    result = _worker(registry, retention_seconds=3600).run_once()
    assert (result.purged_sessions, result.newly_expired) == (0, 1)
    with pytest.raises(UnauthorizedError) as exc:
        registry.authenticate(cred.access_token)
    assert exc.value.error == "session_expired"  # informative error still available


def test_run_once_drains_in_batches_up_to_cap(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock)
    for _ in range(7):
        registry.create_session(CONSENT)
    fake_clock.advance(TTL)
    capped = _worker(registry, batch_limit=2, max_batches_per_run=2).run_once()
    assert (capped.purged_sessions, capped.batches, capped.remaining_due) == (4, 2, 3)
    rest = _worker(registry, batch_limit=2).run_once()
    assert (rest.purged_sessions, rest.remaining_due) == (3, 0)
    assert registry.stored_session_count() == 0


def test_run_once_with_nothing_due(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock)
    registry.create_session(CONSENT)
    result = _worker(registry).run_once()
    assert (result.purged_sessions, result.newly_expired, result.batches) == (0, 0, 1)


def test_cleanup_never_deletes_frames_or_history(fake_clock: FakeClock) -> None:
    """Metadata purge only: frame/history data is untouched (purge is decision D9)."""
    registry = _registry(fake_clock)
    store = MemoryStore()
    session, _ = registry.create_session(CONSENT)
    store.add_frame(sample_evidence(session_id=session.session_id, frame_id=uuid4()))
    fake_clock.advance(TTL)
    assert _worker(registry).run_once().purged_sessions == 1
    assert len(store.list_frames(session.session_id).frames) == 1


def test_cleanup_module_has_no_access_to_media_or_frame_storage() -> None:
    import app.services.sessions.cleanup as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    imports = [line for line in source.splitlines() if line.startswith(("import ", "from "))]
    assert not any("storage" in line or "vision" in line or "livekit" in line for line in imports)


def test_cleanup_logs_counts_only(fake_clock: FakeClock, caplog: pytest.LogCaptureFixture) -> None:
    registry = _registry(fake_clock)
    session, cred = registry.create_session(CONSENT)
    fake_clock.advance(TTL)
    with caplog.at_level(logging.INFO, logger="app.services.sessions.cleanup"):
        _worker(registry).run_once()
    text = caplog.text
    assert "purged_sessions=1" in text
    assert str(session.session_id) not in text
    assert cred.access_token not in text
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", text)


@pytest.mark.parametrize(
    "overrides",
    [
        {"retention_seconds": -1},
        {"interval_seconds": 0},
        {"batch_limit": 0},
        {"max_batches_per_run": 0},
    ],
)
def test_worker_rejects_invalid_configuration(fake_clock: FakeClock, overrides) -> None:
    with pytest.raises(ValueError):
        _worker(_registry(fake_clock), **overrides)


# ----- background loop -----------------------------------------------------------


def test_background_loop_purges_and_stops(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock)
    registry.create_session(CONSENT)
    fake_clock.advance(TTL)
    worker = _worker(registry, interval_seconds=0.01)

    async def scenario() -> None:
        worker.start()
        assert worker.running
        for _ in range(200):
            if registry.stored_session_count() == 0:
                break
            await asyncio.sleep(0.01)
        await worker.stop()

    asyncio.run(scenario())
    assert registry.stored_session_count() == 0
    assert worker.runs >= 1
    assert not worker.running


def test_background_loop_survives_failures(caplog: pytest.LogCaptureFixture) -> None:
    class FlakyRegistry:
        calls = 0

        def purge_expired(self, *, retention_seconds: int, batch_limit: int = 100) -> PurgeResult:
            FlakyRegistry.calls += 1
            if FlakyRegistry.calls == 1:
                raise RuntimeError("transient")
            return PurgeResult(0, 0, 0, 0)

    worker = _worker(FlakyRegistry(), interval_seconds=0.01)

    async def scenario() -> None:
        worker.start()
        for _ in range(200):
            if worker.runs >= 1:
                break
            await asyncio.sleep(0.01)
        await worker.stop()

    with caplog.at_level(logging.ERROR, logger="app.services.sessions.cleanup"):
        asyncio.run(scenario())
    assert worker.failures >= 1
    assert worker.runs >= 1
    assert "session cleanup run failed" in caplog.text


def test_worker_cannot_start_twice_and_stop_is_idempotent(fake_clock: FakeClock) -> None:
    worker = _worker(_registry(fake_clock))

    async def scenario() -> None:
        worker.start()
        with pytest.raises(RuntimeError):
            worker.start()
        await worker.stop()
        await worker.stop()

    asyncio.run(scenario())
    assert not worker.running


# ----- application lifespan ----------------------------------------------------


def _app_with_env(monkeypatch: pytest.MonkeyPatch, **env: str):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return create_app()


def test_lifespan_starts_and_stops_cleanup_when_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app_with_env(monkeypatch, SESSION_CLEANUP_ENABLED="true")
    with TestClient(app):
        worker = app.state.session_cleanup
        assert isinstance(worker, SessionCleanupWorker)
        assert worker.running
    assert not worker.running
    get_settings.cache_clear()


def test_lifespan_without_cleanup_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    app = _app_with_env(monkeypatch, SESSION_CLEANUP_ENABLED="false")
    with TestClient(app):
        assert app.state.session_cleanup is None
    get_settings.cache_clear()


# ----- settings ------------------------------------------------------------------


def test_cleanup_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.session_cleanup_enabled is True
    assert settings.session_cleanup_interval_seconds == 300
    assert settings.session_cleanup_batch_limit == 500
    assert settings.session_metadata_retention_seconds == 3600


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SESSION_CLEANUP_INTERVAL_SECONDS", "5"),
        ("SESSION_CLEANUP_INTERVAL_SECONDS", "7200"),
        ("SESSION_CLEANUP_BATCH_LIMIT", "0"),
        ("SESSION_METADATA_RETENTION_SECONDS", "-1"),
        ("SESSION_METADATA_RETENTION_SECONDS", "604801"),
    ],
)
def test_cleanup_settings_bounds(name: str, value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{name: value})
