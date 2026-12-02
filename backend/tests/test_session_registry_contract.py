"""Backend-independent behaviour contract for SessionRegistry implementations.

Parametrized over ``memory`` always and ``postgres`` when ``TEST_DATABASE_URL``
is set (see ``tests.integration.postgresql.conftest``). A missing env var is NOT
evidence that PostgreSQL works.
"""

from __future__ import annotations

import os
from uuid import uuid4

import pytest

from app.config import Settings
from app.core.exceptions import ConflictError, UnauthorizedError
from app.schemas.sessions import ConsentInput
from app.services.sessions.factory import (
    POSTGRES_UNAVAILABLE_MESSAGE,
    create_session_registry,
    validate_registry_backend,
)
from app.services.sessions.registry import (
    InMemorySessionRegistry,
    SessionRegistry,
    purge_after,
)
from tests.conftest import FakeClock
from tests.integration.postgresql.conftest import pg_available, pg_conn, pg_migrated  # noqa: F401

SESSION_TTL = 3600
VIEWER_TTL = 600
MAX_VIEWERS = 2

CONSENT = ConsentInput(policy_version="test-v1", camera=True, live_stream=True)


def _registry_backends() -> list[str]:
    backends = ["memory"]
    if os.environ.get("TEST_DATABASE_URL", "").strip():
        backends.append("postgres")
    return backends


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "registry_backend" in metafunc.fixturenames:
        metafunc.parametrize("registry_backend", _registry_backends())


@pytest.fixture
def registry(
    registry_backend: str,
    fake_clock: FakeClock,
    request: pytest.FixtureRequest,
) -> SessionRegistry:
    if registry_backend == "memory":
        return InMemorySessionRegistry(
            session_ttl_seconds=SESSION_TTL,
            viewer_grant_ttl_seconds=VIEWER_TTL,
            max_viewer_grants=MAX_VIEWERS,
            clock=fake_clock,
        )
    if registry_backend == "postgres":
        from app.db.psycopg_adapter import PsycopgSqlConnection
        from app.services.sessions.postgres_registry import PostgresSessionRegistry

        pg_conn = request.getfixturevalue("pg_conn")
        return PostgresSessionRegistry(
            PsycopgSqlConnection(pg_conn),
            pg_conn,
            session_ttl_seconds=SESSION_TTL,
            viewer_grant_ttl_seconds=VIEWER_TTL,
            max_viewer_grants=MAX_VIEWERS,
            metadata_retention_seconds=3600,
            clock=fake_clock,
        )
    raise AssertionError(f"unknown registry backend: {registry_backend}")


# ----- lifecycle and credentials ---------------------------------------------


def test_create_and_authenticate_owner(registry: SessionRegistry) -> None:
    session, credential = registry.create_session(CONSENT)
    principal = registry.authenticate(credential.access_token)
    assert principal.session_id == session.session_id
    assert principal.role == "owner"
    assert credential.expires_at == session.expires_at
    assert session.status == "active"


def test_unknown_and_malformed_tokens_rejected(registry: SessionRegistry) -> None:
    for token in ("", "garbage", "vs_unknown"):
        with pytest.raises(UnauthorizedError):
            registry.authenticate(token)


def test_consent_replacement_is_recorded(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    session, _ = registry.create_session(CONSENT)
    fake_clock.advance(5)
    updated = registry.update_consent(
        session.session_id, ConsentInput(policy_version="test-v2", camera=False)
    )
    assert updated.consent.camera is False
    assert updated.consent.policy_version == "test-v2"
    assert updated.consent.recorded_at > session.consent.recorded_at
    assert registry.consent_for(session.session_id) == updated.consent


def test_viewer_grant_limit(registry: SessionRegistry) -> None:
    session, _ = registry.create_session(CONSENT)
    for _ in range(MAX_VIEWERS):
        assert registry.issue_viewer_credential(session.session_id).role == "viewer"
    with pytest.raises(ConflictError):
        registry.issue_viewer_credential(session.session_id)


def test_end_revokes_all_credentials(registry: SessionRegistry) -> None:
    session, owner = registry.create_session(CONSENT)
    viewer = registry.issue_viewer_credential(session.session_id)
    ended = registry.end_session(session.session_id)
    assert ended.status == "ended"
    for token in (owner.access_token, viewer.access_token):
        with pytest.raises(UnauthorizedError):
            registry.authenticate(token)


def test_session_and_viewer_expiry(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    session, owner = registry.create_session(CONSENT)
    viewer = registry.issue_viewer_credential(session.session_id)
    fake_clock.advance(VIEWER_TTL + 1)
    with pytest.raises(UnauthorizedError) as viewer_exc:
        registry.authenticate(viewer.access_token)
    assert viewer_exc.value.error == "credential_expired"
    registry.authenticate(owner.access_token)
    fake_clock.advance(SESSION_TTL)
    with pytest.raises(UnauthorizedError) as owner_exc:
        registry.authenticate(owner.access_token)
    assert owner_exc.value.error == "session_expired"


def test_clock_is_exposed(registry: SessionRegistry, fake_clock: FakeClock) -> None:
    assert registry.now() == fake_clock.now


# ----- consent generations (LiveKit room isolation, D21) ----------------------


def test_media_withdrawal_moves_session_to_next_room_generation(registry: SessionRegistry) -> None:
    full = ConsentInput(policy_version="t", camera=True, microphone=True, live_stream=True)
    session, _ = registry.create_session(full)
    sid = session.session_id
    assert session.room_name == f"assist-{sid}"
    assert registry.update_consent(sid, ConsentInput(policy_version="t", camera=True)).room_name == f"assist-{sid}-g1"
    assert registry.update_consent(sid, full).room_name == f"assist-{sid}-g1"  # re-grant keeps g1
    assert registry.update_consent(sid, ConsentInput(policy_version="t")).room_name == f"assist-{sid}-g2"
    assert registry.get_session(sid).room_name == f"assist-{sid}-g2"


def test_non_withdrawing_consent_change_keeps_room(registry: SessionRegistry) -> None:
    session, _ = registry.create_session(CONSENT)
    more = ConsentInput(policy_version="t2", camera=True, microphone=True, live_stream=True)
    assert registry.update_consent(session.session_id, more).room_name == session.room_name


def test_room_generations_are_per_session(registry: SessionRegistry) -> None:
    a, _ = registry.create_session(CONSENT)
    b, _ = registry.create_session(CONSENT)
    registry.update_consent(a.session_id, ConsentInput(policy_version="t"))
    assert registry.get_session(b.session_id).room_name == f"assist-{b.session_id}"


# ----- retention purge -------------------------------------------------------


def test_purge_requires_valid_arguments(registry: SessionRegistry) -> None:
    with pytest.raises(ValueError):
        registry.purge_expired(retention_seconds=-1)
    with pytest.raises(ValueError):
        registry.purge_expired(retention_seconds=0, batch_limit=0)


def test_purge_never_touches_active_sessions(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    session, owner = registry.create_session(CONSENT)
    fake_clock.advance(SESSION_TTL - 1)
    result = registry.purge_expired(retention_seconds=0)
    assert result.purged_sessions == 0
    assert registry.authenticate(owner.access_token).session_id == session.session_id


def test_purge_boundary_respects_retention_window(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    session, _ = registry.create_session(CONSENT)
    retention = 300
    fake_clock.advance(SESSION_TTL + retention - 1)
    assert registry.purge_expired(retention_seconds=retention).purged_sessions == 0
    assert registry.get_session(session.session_id).status == "expired"

    fake_clock.advance(1)
    result = registry.purge_expired(retention_seconds=retention)
    assert result.purged_sessions == 1
    assert result.purged_credentials == 1
    with pytest.raises(UnauthorizedError):
        registry.get_session(session.session_id)


def test_ended_session_purged_after_expiry_plus_retention(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    session, owner = registry.create_session(CONSENT)
    viewer = registry.issue_viewer_credential(session.session_id)
    fake_clock.advance(10)
    registry.end_session(session.session_id)
    fake_clock.advance(SESSION_TTL)  # now past expires_at
    result = registry.purge_expired(retention_seconds=0)
    assert result.purged_sessions == 1
    assert result.purged_credentials == 2
    for token in (owner.access_token, viewer.access_token):
        with pytest.raises(UnauthorizedError):
            registry.authenticate(token)


def test_purge_batch_limit_reports_remaining(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    for _ in range(5):
        registry.create_session(CONSENT)
    fake_clock.advance(SESSION_TTL)
    first = registry.purge_expired(retention_seconds=0, batch_limit=2)
    assert (first.purged_sessions, first.remaining_due) == (2, 3)
    second = registry.purge_expired(retention_seconds=0, batch_limit=10)
    assert (second.purged_sessions, second.remaining_due) == (3, 0)


def test_purge_is_idempotent(registry: SessionRegistry, fake_clock: FakeClock) -> None:
    registry.create_session(CONSENT)
    fake_clock.advance(SESSION_TTL)
    assert registry.purge_expired(retention_seconds=0).purged_sessions == 1
    again = registry.purge_expired(retention_seconds=0)
    assert (again.purged_sessions, again.newly_expired) == (0, 0)


# ----- audit evidence --------------------------------------------------------


def test_lifecycle_audit_trail(registry: SessionRegistry, fake_clock: FakeClock) -> None:
    session, _ = registry.create_session(CONSENT)
    registry.update_consent(session.session_id, CONSENT)
    registry.end_session(session.session_id)
    registry.end_session(session.session_id)  # second end must not duplicate
    fake_clock.advance(SESSION_TTL)
    registry.purge_expired(retention_seconds=0)
    actions = [e.action for e in registry.audit_events(session.session_id)]
    assert actions == [
        "session_created",
        "consent_updated",
        "session_ended",
        "session_purged",
    ]


def test_expiry_audited_once_and_survives_purge(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    session, _ = registry.create_session(CONSENT)
    fake_clock.advance(SESSION_TTL)
    first = registry.purge_expired(retention_seconds=3600)
    second = registry.purge_expired(retention_seconds=3600)
    assert (first.newly_expired, second.newly_expired) == (1, 0)
    fake_clock.advance(3600)
    registry.purge_expired(retention_seconds=3600)
    actions = [e.action for e in registry.audit_events(session.session_id)]
    assert actions.count("session_expired") == 1
    assert actions[-1] == "session_purged"


def test_audit_events_contain_no_personal_content(
    registry: SessionRegistry, fake_clock: FakeClock
) -> None:
    session, owner = registry.create_session(CONSENT)
    registry.issue_viewer_credential(session.session_id)
    registry.end_session(session.session_id)
    fake_clock.advance(SESSION_TTL)
    registry.purge_expired(retention_seconds=0)
    allowed_keys = {"revoked_credentials", "credentials_deleted", "retention_seconds"}
    for event in registry.audit_events():
        assert set(event.details) <= allowed_keys
        assert all(isinstance(v, int) for v in event.details.values())
        assert owner.access_token not in repr(event)
        assert "test-v1" not in repr(event)  # not even the consent policy text id


def test_audit_events_filter_by_session(registry: SessionRegistry) -> None:
    a, _ = registry.create_session(CONSENT)
    b, _ = registry.create_session(CONSENT)
    assert {e.session_id for e in registry.audit_events(a.session_id)} == {a.session_id}
    assert registry.audit_events(uuid4()) == []
    assert len(registry.audit_events()) == 2 and b.session_id in {
        e.session_id for e in registry.audit_events()
    }


# ----- purge_after rule and backend selection --------------------------------


def test_purge_after_rule(fake_clock: FakeClock) -> None:
    from datetime import timedelta

    expires = fake_clock.now
    ended_early = expires - timedelta(minutes=30)
    ended_late = expires + timedelta(minutes=5)
    window = timedelta(hours=1)
    assert purge_after(expires, None, window) == expires + window
    assert purge_after(expires, ended_early, window) == expires + window
    assert purge_after(expires, ended_late, window) == ended_late + window


def test_memory_backend_is_default() -> None:
    settings = Settings(_env_file=None)
    assert settings.session_registry_backend == "memory"
    assert isinstance(create_session_registry(settings), InMemorySessionRegistry)


def test_postgres_backend_fails_closed_without_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(_env_file=None, APP_ENV="development", SESSION_REGISTRY_BACKEND="postgres")
    with pytest.raises(RuntimeError) as exc:
        validate_registry_backend(settings)
    assert str(exc.value) == POSTGRES_UNAVAILABLE_MESSAGE
    with pytest.raises(RuntimeError):
        create_session_registry(settings)


def test_postgres_backend_refused_at_app_startup_without_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_REGISTRY_BACKEND", "postgres")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="DATABASE_URL"):
            create_app()
    finally:
        get_settings.cache_clear()
