"""Task 45 — sequential inference: at most one heavy local model call at a time.

YOLO, OCR, CLIP, SmolVLM and Whisper each fit an 8 GB laptop alone, but not
all at once. Every heavy local inference (and SmolVLM loading) runs inside
``heavy_inference(stage)``, which is a process-wide mutex. Callers queue; they
are never rejected here. Per-step timeouts (``InferenceExecutor``) still apply,
so time spent waiting for the gate counts towards a step's timeout.

The gate is re-entrant for the same thread so a gated call can safely call
another gated helper. Remote providers (``local_llm`` over HTTP) are not gated:
their memory lives on another machine.

``stats()`` exposes content-free counters (calls, waits, max concurrency seen)
for tests and diagnostics.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager


class InferenceGate:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._meta = threading.Lock()
        self._active = 0
        self._max_active = 0
        self._calls: dict[str, int] = {}
        self._waited = 0
        self._local = threading.local()

    @contextmanager
    def hold(self, stage: str) -> Iterator[None]:
        depth = getattr(self._local, "depth", 0)
        started = time.perf_counter()
        self._lock.acquire()
        try:
            self._local.depth = depth + 1
            if depth == 0:
                with self._meta:
                    if time.perf_counter() - started > 0.001:
                        self._waited += 1
                    self._active += 1
                    self._max_active = max(self._max_active, self._active)
                    self._calls[stage] = self._calls.get(stage, 0) + 1
            try:
                yield
            finally:
                if depth == 0:
                    with self._meta:
                        self._active -= 1
                self._local.depth = depth
        finally:
            self._lock.release()

    def stats(self) -> dict:
        with self._meta:
            return {
                "active": self._active,
                "max_concurrent": self._max_active,
                "waited": self._waited,
                "calls": dict(self._calls),
            }

    def reset_stats(self) -> None:
        with self._meta:
            self._max_active = self._active
            self._calls = {}
            self._waited = 0


GATE = InferenceGate()


def heavy_inference(stage: str):
    """Context manager: run one heavy local model call (queued, process-wide)."""
    return GATE.hold(stage)
