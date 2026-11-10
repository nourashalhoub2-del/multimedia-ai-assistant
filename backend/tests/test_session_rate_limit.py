"""Abuse protection for unauthenticated session creation.

Covers the per-client sliding-window rate limit (429 + Retry-After), the global
active-session cap (503 session_capacity_reached) and the bounded audit log.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.deps import get_session_rate_limiter, get_session_registry
from app.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.schemas.sessions import ConsentInput
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import InMemorySessionRegistry
from tests.conftest import FakeClock

CONSENT_BODY = {"consent": {"policy_version": "test-v1", "camera": True, "live_stream": True}}
CONSENT = ConsentInput(policy_version="test-v1")


def _limiter(clock: FakeClock, max_requests: int = 3, window: int = 60, keys: int = 100):
    return SlidingWindowRateLimiter(
        max_requests=max_requests, window_seconds=window, max_tracked_keys=keys, clock=clock
    )


# ----- limiter unit tests ------------------------------------------------------


def test_limiter_allows_up_to_limit_then_blocks(fake_clock: FakeClock) -> None:
    limiter = _limiter(fake_clock)
    decisions = [limiter.check("a") for _ in range(4)]
    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert [d.remaining for d in decisions[:3]] == [2, 1, 0]
    assert decisions[3].retry_after_seconds == 60


def test_limiter_window_slides_and_rejections_are_not_recorded(fake_clock: FakeClock) -> None:
    limiter = _limiter(fake_clock, max_requests=2, window=10)
    assert limiter.check("a").allowed
    fake_clock.advance(4)
    assert limiter.check("a").allowed
    for _ in range(20):  # hammering while blocked must not extend the block
        blocked = limiter.check("a")
        assert not blocked.allowed
    assert blocked.retry_after_seconds == 6
    fake_clock.advance(6)
    assert limiter.check("a").allowed  # first hit left the window
    assert not limiter.check("a").allowed
    fake_clock.advance(4)
    assert limiter.check("a").allowed


def test_limiter_keys_are_independent(fake_clock: FakeClock) -> None:
    limiter = _limiter(fake_clock, max_requests=1)
    assert limiter.check("a").allowed
    assert not limiter.check("a").allowed
    assert limiter.check("b").allowed


def test_limiter_tracked_keys_are_bounded(fake_clock: FakeClock) -> None:
    limiter = _limiter(fake_clock, max_requests=1, window=10, keys=5)
    for i in range(50):
        limiter.check(f"client-{i}")
        assert limiter.tracked_keys <= 5
    # Stale keys are evicted first, so a fresh key is still admitted.
    fake_clock.advance(11)
    assert limiter.check("new").allowed
    assert limiter.tracked_keys <= 5


def test_limiter_recently_seen_key_survives_lru_eviction(fake_clock: FakeClock) -> None:
    limiter = _limiter(fake_clock, max_requests=1, window=60, keys=3)
    limiter.check("attacker")
    limiter.check("x")
    limiter.check("y")
    assert not limiter.check("attacker").allowed  # touch -> most recent
    limiter.check("z")  # evicts least-recent key ("x"), not "attacker"
    assert not limiter.check("attacker").allowed


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_requests": 0, "window_seconds": 1},
        {"max_requests": 1, "window_seconds": 0},
        {"max_requests": 1, "window_seconds": 1, "max_tracked_keys": 0},
    ],
)
def test_limiter_rejects_invalid_configuration(kwargs: dict[str, int]) -> None:
    with pytest.raises(ValueError):
        SlidingWindowRateLimiter(**kwargs)


# ----- API: POST /sessions rate limit -----------------------------------------


@pytest.fixture
def limited_client(secure_client: TestClient, fake_clock: FakeClock) -> SlidingWindowRateLimiter:
    limiter = _limiter(fake_clock, max_requests=3, window=60)
    secure_client.app.dependency_overrides[get_session_rate_limiter] = lambda: limiter
    return limiter


def test_session_creation_rate_limited_with_retry_after(
    secure_client: TestClient, limited_client: SlidingWindowRateLimiter
) -> None:
    statuses = [secure_client.post("/api/v1/sessions", json=CONSENT_BODY).status_code for _ in range(3)]
    assert statuses == [201, 201, 201]
    blocked = secure_client.post("/api/v1/sessions", json=CONSENT_BODY)
    assert blocked.status_code == 429
    assert blocked.json()["error"] == "rate_limited"
    assert "credential" not in blocked.json()
    assert blocked.headers["retry-after"] == "60"


def test_rate_limited_request_creates_no_session(
    secure_client: TestClient,
    limited_client: SlidingWindowRateLimiter,
    session_registry: InMemorySessionRegistry,
) -> None:
    for _ in range(6):
        secure_client.post("/api/v1/sessions", json=CONSENT_BODY)
    assert session_registry.stored_session_count() == 3


def test_rate_limit_recovers_after_window(
    secure_client: TestClient, limited_client: SlidingWindowRateLimiter, fake_clock: FakeClock
) -> None:
    for _ in range(3):
        secure_client.post("/api/v1/sessions", json=CONSENT_BODY)
    assert secure_client.post("/api/v1/sessions", json=CONSENT_BODY).status_code == 429
    fake_clock.advance(60)
    assert secure_client.post("/api/v1/sessions", json=CONSENT_BODY).status_code == 201


def test_invalid_bodies_consume_the_limit(
    secure_client: TestClient, limited_client: SlidingWindowRateLimiter
) -> None:
    for _ in range(3):
        assert secure_client.post("/api/v1/sessions", json={}).status_code == 422
    assert secure_client.post("/api/v1/sessions", json=CONSENT_BODY).status_code == 429


def test_forwarded_headers_cannot_bypass_the_limit(
    secure_client: TestClient, limited_client: SlidingWindowRateLimiter
) -> None:
    for i in range(3):
        secure_client.post(
            "/api/v1/sessions", json=CONSENT_BODY, headers={"X-Forwarded-For": f"10.0.0.{i}"}
        )
    spoofed = secure_client.post(
        "/api/v1/sessions",
        json=CONSENT_BODY,
        headers={"X-Forwarded-For": "203.0.113.9", "X-Real-IP": "203.0.113.9"},
    )
    assert spoofed.status_code == 429


def _proxied_client(
    secure_client: TestClient, trusted_hosts: str
) -> TestClient:
    """Wrap the app in uvicorn's real ProxyHeadersMiddleware (as --proxy-headers does)."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    return TestClient(ProxyHeadersMiddleware(secure_client.app, trusted_hosts=trusted_hosts))


def test_untrusted_peer_cannot_spoof_through_uvicorn_proxy_headers(
    secure_client: TestClient, limited_client: SlidingWindowRateLimiter
) -> None:
    # TestClient's peer is "testclient", which is not in the trusted list, so
    # uvicorn ignores X-Forwarded-For, exactly as for any remote client by default.
    proxied = _proxied_client(secure_client, trusted_hosts="127.0.0.1")
    codes = [
        proxied.post(
            "/api/v1/sessions", json=CONSENT_BODY, headers={"X-Forwarded-For": f"198.51.100.{i}"}
        ).status_code
        for i in range(4)
    ]
    assert codes == [201, 201, 201, 429]


def test_trusted_peer_can_set_key_which_is_why_proxy_trust_must_be_configured(
    secure_client: TestClient, limited_client: SlidingWindowRateLimiter
) -> None:
    """Documents the deployment requirement (D14): a trusted peer controls the key.

    Live check with uvicorn 0.32.1 defaults (proxy headers on, 127.0.0.1 trusted)
    showed the same bypass for local connections; --no-proxy-headers removed it.
    """
    proxied = _proxied_client(secure_client, trusted_hosts="*")
    codes = [
        proxied.post(
            "/api/v1/sessions", json=CONSENT_BODY, headers={"X-Forwarded-For": f"198.51.100.{i}"}
        ).status_code
        for i in range(4)
    ]
    assert codes == [201, 201, 201, 201]


def test_rate_limit_does_not_affect_authenticated_routes(
    secure_client: TestClient, limited_client: SlidingWindowRateLimiter
) -> None:
    bodies = [secure_client.post("/api/v1/sessions", json=CONSENT_BODY).json() for _ in range(3)]
    assert secure_client.post("/api/v1/sessions", json=CONSENT_BODY).status_code == 429
    session_id = bodies[0]["session"]["session_id"]
    token = bodies[0]["credential"]["access_token"]
    for _ in range(10):
        response = secure_client.get(
            f"/api/v1/sessions/{session_id}", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200


def test_rate_limit_configured_from_environment(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("SESSION_CREATE_RATE_LIMIT", "2")
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        codes = [client.post("/api/v1/sessions", json=CONSENT_BODY).status_code for _ in range(3)]
    get_settings.cache_clear()
    assert codes == [201, 201, 429]


def test_openapi_documents_429_and_capacity(secure_client: TestClient) -> None:
    responses = secure_client.get("/openapi.json").json()["paths"]["/api/v1/sessions"]["post"]["responses"]
    assert {"201", "422", "429", "503"} <= set(responses)


# ----- global active-session cap ----------------------------------------------


def _capped_registry(clock: FakeClock, cap: int = 2) -> InMemorySessionRegistry:
    return InMemorySessionRegistry(
        session_ttl_seconds=600,
        viewer_grant_ttl_seconds=60,
        max_viewer_grants=1,
        max_active_sessions=cap,
        clock=clock,
    )


def test_registry_refuses_sessions_beyond_active_cap(fake_clock: FakeClock) -> None:
    registry = _capped_registry(fake_clock)
    registry.create_session(CONSENT)
    registry.create_session(CONSENT)
    with pytest.raises(ServiceUnavailableError) as exc:
        registry.create_session(CONSENT)
    assert exc.value.error == "session_capacity_reached"
    assert registry.active_session_count() == 2


def test_ended_and_expired_sessions_free_capacity(fake_clock: FakeClock) -> None:
    registry = _capped_registry(fake_clock)
    first, _ = registry.create_session(CONSENT)
    registry.create_session(CONSENT)
    registry.end_session(first.session_id)
    registry.create_session(CONSENT)  # ended session no longer counts
    fake_clock.advance(600)
    registry.create_session(CONSENT)  # expired sessions no longer count
    registry.create_session(CONSENT)
    assert registry.active_session_count() == 2
    assert registry.stored_session_count() == 5  # until cleanup purges them


def test_capacity_error_over_http(secure_client: TestClient, fake_clock: FakeClock) -> None:
    registry = _capped_registry(fake_clock, cap=1)
    secure_client.app.dependency_overrides[get_session_registry] = lambda: registry
    assert secure_client.post("/api/v1/sessions", json=CONSENT_BODY).status_code == 201
    full = secure_client.post("/api/v1/sessions", json=CONSENT_BODY)
    assert full.status_code == 503
    assert full.json()["error"] == "session_capacity_reached"
    assert "credential" not in full.json()


def test_registry_rejects_invalid_bounds(fake_clock: FakeClock) -> None:
    with pytest.raises(ValueError):
        _capped_registry(fake_clock, cap=0)
    with pytest.raises(ValueError):
        InMemorySessionRegistry(
            session_ttl_seconds=600,
            viewer_grant_ttl_seconds=60,
            max_viewer_grants=1,
            max_audit_events=0,
        )


# ----- bounded audit log -------------------------------------------------------


def test_audit_log_is_bounded_and_counts_drops(fake_clock: FakeClock) -> None:
    registry = InMemorySessionRegistry(
        session_ttl_seconds=600,
        viewer_grant_ttl_seconds=60,
        max_viewer_grants=1,
        max_audit_events=3,
        clock=fake_clock,
    )
    sessions = [registry.create_session(CONSENT)[0] for _ in range(5)]
    events = registry.audit_events()
    assert len(events) == 3
    assert registry.audit_events_dropped == 2
    assert [e.session_id for e in events] == [s.session_id for s in sessions[2:]]


# ----- settings ------------------------------------------------------------------


def test_abuse_protection_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.session_create_rate_limit == 10
    assert settings.session_create_rate_window_seconds == 60
    assert settings.max_active_sessions == 500
    assert settings.max_audit_events == 10_000


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("SESSION_CREATE_RATE_LIMIT", "0"),
        ("SESSION_CREATE_RATE_WINDOW_SECONDS", "0"),
        ("MAX_ACTIVE_SESSIONS", "0"),
        ("MAX_AUDIT_EVENTS", "10"),
    ],
)
def test_abuse_protection_settings_cannot_be_disabled(name: str, value: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{name: value})
