"""LiveKit readiness: retry backoff/boundaries, token rate limit, status reporting.

Fake room service only (no LiveKit server). MEDIA_STREAMING_ENABLED is enabled
per-test in development, as in the existing token tests; the default stays off.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from tests.test_livekit_room_control import FakeRoomService, _controller, _room
from tests.test_livekit_token_api import _auth, _session, livekit_env  # noqa: F401 (fixture)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now


def test_pending_close_backs_off_exponentially_and_is_never_abandoned() -> None:
    clock = Clock()
    service = FakeRoomService([ConnectionError()] * 6)
    rooms = _controller(service, clock=clock, retry_base_seconds=30, retry_max_seconds=100)
    room = _room()
    with pytest.raises(Exception):
        rooms.close_room(room, reason="session_ended")
    assert rooms.retry_pending().attempted == 0  # not due yet (30 s)
    clock.now += timedelta(seconds=31)
    assert rooms.retry_pending().attempted == 1  # fails again -> next in 60 s
    clock.now += timedelta(seconds=31)
    assert rooms.retry_pending().attempted == 0
    clock.now += timedelta(seconds=30)
    assert rooms.retry_pending().attempted == 1  # -> 100 s (capped, not 120)
    clock.now += timedelta(seconds=101)
    assert rooms.retry_pending().attempted == 1
    assert rooms.pending_count == 1 and rooms.is_retired(room)
    service.outcomes = []
    clock.now += timedelta(seconds=101)
    result = rooms.retry_pending()
    assert result.closed == 1 and rooms.pending_count == 0 and rooms.is_retired(room)


def test_retry_run_is_capped() -> None:
    service = FakeRoomService([ConnectionError()] * 10)
    rooms = _controller(service, max_retries_per_run=3)
    for _ in range(10):
        try:
            rooms.close_room(_room(), reason="session_ended")
        except Exception:  # noqa: BLE001
            pass
    service.outcomes = []
    assert rooms.retry_pending().attempted == 3
    assert rooms.pending_count == 7


def test_factory_enables_backoff(monkeypatch) -> None:
    from app.config import Settings
    from app.services.livekit.room_control_factory import create_room_controller

    s = Settings(APP_ENV="development", LIVEKIT_ROOM_CONTROL="livekit", LIVEKIT_URL="ws://127.0.0.1:7880",
                 LIVEKIT_API_KEY="k", LIVEKIT_API_SECRET="s" * 32, LIVEKIT_ROOM_CONTROL_RETRY_INTERVAL_SECONDS=45)
    controller = create_room_controller(s)
    assert controller._retry_base == 45.0 and controller._retry_max == 900.0


def test_token_rate_limit_per_session(secure_client: TestClient, livekit_env, monkeypatch) -> None:  # noqa: F811
    from app.api.deps import init_token_rate_limiter
    from app.services.sessions.rate_limit import SlidingWindowRateLimiter

    init_token_rate_limiter(SlidingWindowRateLimiter(max_requests=3, window_seconds=60))
    sid, owner = _session(secure_client)
    other_sid, other = _session(secure_client)
    codes = [
        secure_client.post("/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"},
                           headers=_auth(owner)).status_code
        for _ in range(4)
    ]
    assert codes == [200, 200, 200, 429]
    r = secure_client.post("/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_auth(owner))
    assert r.json()["error"] == "livekit_token_rate_limited" and int(r.headers["Retry-After"]) >= 1
    # Another session has its own budget.
    assert secure_client.post("/api/v1/livekit/token", json={"session_id": other_sid, "role": "publisher"},
                              headers=_auth(other)).status_code == 200


def test_unauthorised_token_requests_do_not_consume_budget(secure_client: TestClient, livekit_env) -> None:  # noqa: F811
    from app.api.deps import init_token_rate_limiter
    from app.services.sessions.rate_limit import SlidingWindowRateLimiter

    init_token_rate_limiter(SlidingWindowRateLimiter(max_requests=1, window_seconds=60))
    sid, owner = _session(secure_client)
    _, attacker = _session(secure_client)
    for _ in range(5):
        assert secure_client.post("/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"},
                                  headers=_auth(attacker)).status_code == 403
    assert secure_client.post("/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"},
                              headers=_auth(owner)).status_code == 200


def test_streaming_stays_disabled_by_default(secure_client: TestClient) -> None:
    sid, owner = _session(secure_client)
    r = secure_client.post("/api/v1/livekit/token", json={"session_id": sid, "role": "publisher"}, headers=_auth(owner))
    assert r.status_code == 503
    caps = secure_client.get("/api/v1/capabilities").json()
    assert caps["media_streaming_enabled"] is False
    assert caps["livekit"]["room_control"] == "none" and "room" not in str(caps["livekit"]).replace("room_control", "")
