"""Ephemeral session-scoped RGB previews for local VLM inference (never persisted)."""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class FrameVlmImage:
    rgb: bytes
    width: int
    height: int


class EphemeralVlmFrameCache:
    """Bounded in-memory cache; cleared when sessions are forgotten."""

    def __init__(
        self,
        *,
        max_frames_per_session: int = 8,
        max_sessions: int = 32,
    ) -> None:
        if max_frames_per_session < 1:
            raise ValueError("max_frames_per_session must be >= 1")
        if max_sessions < 1:
            raise ValueError("max_sessions must be >= 1")
        self._max_frames = max_frames_per_session
        self._max_sessions = max_sessions
        self._lock = threading.Lock()
        self._by_session: OrderedDict[UUID, OrderedDict[UUID, FrameVlmImage]] = OrderedDict()

    def put(self, session_id: UUID, frame_id: UUID, rgb: bytes, width: int, height: int) -> None:
        expected = width * height * 3
        if width < 1 or height < 1 or len(rgb) != expected:
            raise ValueError("invalid RGB preview dimensions")
        image = FrameVlmImage(rgb=rgb, width=width, height=height)
        with self._lock:
            bucket = self._by_session.get(session_id)
            if bucket is None:
                bucket = OrderedDict()
                self._by_session[session_id] = bucket
            bucket[frame_id] = image
            bucket.move_to_end(frame_id)
            while len(bucket) > self._max_frames:
                bucket.popitem(last=False)
            self._by_session.move_to_end(session_id)
            while len(self._by_session) > self._max_sessions:
                self._by_session.popitem(last=False)

    def get(self, session_id: UUID, frame_id: UUID) -> FrameVlmImage | None:
        with self._lock:
            bucket = self._by_session.get(session_id)
            if bucket is None:
                return None
            return bucket.get(frame_id)

    def forget_session(self, session_id: UUID) -> int:
        with self._lock:
            bucket = self._by_session.pop(session_id, None)
            return len(bucket) if bucket is not None else 0
