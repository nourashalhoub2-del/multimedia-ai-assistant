"""In-process sliding-window rate limiter for unauthenticated endpoints.

Scope and limits (documented in docs/session-auth-contract.md §2.7):
  * per-process memory only: limits are per uvicorn worker and reset on restart;
  * keyed by the ASGI client address (``request.client.host``). The app never
    reads X-Forwarded-For itself, BUT uvicorn's default ``--proxy-headers``
    rewrites the client address from X-Forwarded-For for connections from
    FORWARDED_ALLOW_IPS (default 127.0.0.1). Run with ``--no-proxy-headers``
    unless behind a trusted proxy, and then set ``--forwarded-allow-ips`` to that
    proxy only (contract §2.7, decision D14). Without proxy trust, all clients
    behind one reverse proxy/NAT share a bucket;
  * the number of tracked keys is bounded. When the bound is reached, keys whose
    window has elapsed are dropped first, then the least recently seen key.
"""

from __future__ import annotations

import math
import threading
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from app.core.datetime_utils import utc_now

Clock = Callable[[], datetime]


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    def __init__(
        self,
        *,
        max_requests: int,
        window_seconds: int,
        max_tracked_keys: int = 10_000,
        clock: Clock = utc_now,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be >= 1")
        if window_seconds < 1:
            raise ValueError("window_seconds must be >= 1")
        if max_tracked_keys < 1:
            raise ValueError("max_tracked_keys must be >= 1")
        self._max = max_requests
        self._window = float(window_seconds)
        self._max_keys = max_tracked_keys
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()

    def _prune(self, hits: deque[float], now: float) -> None:
        while hits and hits[0] <= now - self._window:
            hits.popleft()

    def _evict_if_needed(self, now: float) -> None:
        if len(self._hits) < self._max_keys:
            return
        for key in [k for k, h in self._hits.items() if not h or h[-1] <= now - self._window]:
            del self._hits[key]
        while len(self._hits) >= self._max_keys:
            self._hits.popitem(last=False)

    def check(self, key: str) -> RateLimitDecision:
        """Record one attempt for ``key`` and decide whether it is allowed.

        Rejected attempts are not recorded, so a blocked client recovers once
        its earlier attempts leave the window.
        """
        now = self._clock().timestamp()
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                self._evict_if_needed(now)
                hits = deque()
                self._hits[key] = hits
            else:
                self._hits.move_to_end(key)
            self._prune(hits, now)
            if len(hits) >= self._max:
                retry = max(1, math.ceil(hits[0] + self._window - now))
                return RateLimitDecision(False, 0, retry)
            hits.append(now)
            return RateLimitDecision(True, self._max - len(hits), 0)

    @property
    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._hits)
