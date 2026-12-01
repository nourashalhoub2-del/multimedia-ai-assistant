"""Task 45 — sequential inference: at most one heavy local model call at a time.

YOLO, OCR, CLIP, SmolVLM and Whisper each fit an 8 GB laptop alone, but not
all at once. Every heavy local inference (and SmolVLM loading) runs inside
``heavy_inference(stage)``, which is a process-wide mutex. Background callers
queue; latency-sensitive VLM calls use ``blocking=False`` and fall back to
verified evidence when busy. Per-step timeouts (``InferenceExecutor``) still apply,
so time spent waiting for the gate counts towards a step's timeout.

The gate is re-entrant for the same thread so a gated call can safely call
another gated helper. Remote providers (``local_llm`` over HTTP) are not gated:
their memory lives on another machine.

``stats()`` exposes content-free counters (calls, waits, max concurrency seen)
for tests and diagnostics.

Live CPU streaming has two explicitly bounded exceptions: a single ONNX preview
detector executor keeps boxes current, and a single OCR child isolates native
recognition from the RTC/API process. Only one OCR capture may be outstanding;
its late reply is discarded after a deadline. Other heavy parent-process calls
continue to use this gate.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from app.services.questions.diagnostics import add_time


class InferenceBusy(RuntimeError):
    """A latency-sensitive caller declined to queue behind another model."""


class InferenceGate:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._meta = threading.Lock()
        self._active = 0
        self._max_active = 0
        self._calls: dict[str, int] = {}
        self._waited = 0
        self._local = threading.local()
        self._wait_seconds: dict[str, float] = {}
        self._turn = threading.Condition()
        self._waiting: deque[object] = deque()
        self._owner: int | None = None

    @contextmanager
    def hold(self, stage: str, *, blocking: bool = True, timeout_seconds: float | None = None) -> Iterator[None]:
        depth = getattr(self._local, "depth", 0)
        started = time.perf_counter()
        # FIFO between heavy calls: repeated vision steps cannot continually
        # reacquire ahead of an already-waiting detector or speech call.
        if depth == 0:
            ticket = object()
            with self._turn:
                if not blocking and (self._owner is not None or self._waiting):
                    raise InferenceBusy("another local inference is running or waiting")
                self._waiting.append(ticket)
                try:
                    while self._owner is not None or self._waiting[0] is not ticket:
                        remaining = None if timeout_seconds is None else timeout_seconds - (time.perf_counter()-started)
                        if remaining is not None and remaining <= 0:
                            add_time("inference_gate_wait_ms", time.perf_counter()-started)
                            raise InferenceBusy("inference gate wait timed out")
                        self._turn.wait(remaining)
                    self._waiting.popleft()
                    self._owner = threading.get_ident()
                except BaseException:
                    self._waiting.remove(ticket)
                    self._turn.notify_all()
                    raise
        if not self._lock.acquire(blocking=blocking):
            raise InferenceBusy("another local inference is running")
        try:
            elapsed = time.perf_counter() - started
            add_time("inference_gate_wait_ms", elapsed)
            self._local.depth = depth + 1
            if depth == 0:
                with self._meta:
                    if time.perf_counter() - started > 0.001:
                        self._waited += 1
                    self._active += 1
                    self._max_active = max(self._max_active, self._active)
                    self._calls[stage] = self._calls.get(stage, 0) + 1
                    self._wait_seconds[stage] = self._wait_seconds.get(stage, 0.0) + elapsed
            try:
                yield
            finally:
                if depth == 0:
                    with self._meta:
                        self._active -= 1
                self._local.depth = depth
        finally:
            self._lock.release()
            if depth == 0:
                with self._turn:
                    self._owner = None
                    self._turn.notify_all()

    def stats(self) -> dict:
        with self._meta:
            return {
                "active": self._active,
                "max_concurrent": self._max_active,
                "waited": self._waited,
                "calls": dict(self._calls),
                "wait_seconds_by_stage": dict(self._wait_seconds),
            }

    def reset_stats(self) -> None:
        with self._meta:
            self._max_active = self._active
            self._calls = {}
            self._waited = 0
            self._wait_seconds = {}


GATE = InferenceGate()


def heavy_inference(stage: str, *, blocking: bool = True, timeout_seconds: float | None = None):
    """Run one heavy local model call; optionally decline to queue when busy."""
    return GATE.hold(stage, blocking=blocking, timeout_seconds=timeout_seconds)
