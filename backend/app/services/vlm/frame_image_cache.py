"""Ephemeral session-scoped RGB previews for local VLM inference (never persisted)."""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from app.schemas.evidence import FrameEvidence


@dataclass(frozen=True)
class FrameVlmImage:
    rgb: bytes
    width: int
    height: int
    evidence: FrameEvidence | None = None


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
        self._by_session: OrderedDict[UUID, OrderedDict[tuple, FrameVlmImage]] = OrderedDict()
        self._scene_floor: dict[UUID, datetime] = {}
        # Metadata survives RGB eviction and near-duplicate replacement. No pixels.
        self._analysed: dict[UUID, dict[tuple, FrameEvidence]] = {}

    def put(self, session_id: UUID, frame_id: UUID, rgb: bytes, width: int, height: int,
            *, evidence: FrameEvidence | None = None) -> None:
        expected = width * height * 3
        if width < 1 or height < 1 or len(rgb) != expected:
            raise ValueError("invalid RGB preview dimensions")
        if evidence is not None and (evidence.session_id != session_id or evidence.frame_id != frame_id):
            raise ValueError("preview evidence scope mismatch")
        image = FrameVlmImage(rgb=rgb, width=width, height=height, evidence=evidence)
        with self._lock:
            if evidence is not None and (evidence.provenance is None or evidence.provenance.detection.status == "ok"):
                analysed = self._analysed.setdefault(session_id, {})
                analysed[(frame_id, evidence.captured_at)] = evidence
                newest = max(f.captured_at for f in analysed.values())
                self._analysed[session_id] = {k: f for k, f in analysed.items()
                    if (newest - f.captured_at).total_seconds() <= 5}
            bucket = self._by_session.get(session_id)
            if bucket is None:
                bucket = OrderedDict()
                self._by_session[session_id] = bucket
            if evidence is not None and bucket:
                latest = max((p for p in bucket.values() if p.evidence is not None),
                             key=lambda p: p.evidence.captured_at, default=None)
                if latest is not None and evidence.captured_at > latest.evidence.captured_at:
                    floor = self._scene_floor.get(session_id)
                    completed = max((p for p in bucket.values() if p.evidence is not None
                                     and p.evidence.provenance is not None
                                     and p.evidence.provenance.detection.status == "ok"
                                     and (floor is None or p.evidence.captured_at >= floor)),
                                    key=lambda p: p.evidence.captured_at, default=None)
                    if _changed(latest, image) or (completed is not None and _changed(completed, image)):
                        self._scene_floor[session_id] = evidence.captured_at
            if evidence is not None and _preview_only(evidence):
                if any(prior.evidence is not None and _preview_only(prior.evidence)
                       and prior.evidence.captured_at > evidence.captured_at for prior in bucket.values()):
                    return  # late decoder result cannot replace a newer capture
                # Only one unanalysed preview per session. Camera cadence must
                # not evict every slower, verified detection/OCR frame.
                for fid, prior in list(bucket.items()):
                    if prior.evidence is not None and _preview_only(prior.evidence):
                        del bucket[fid]
            # Retained observations may reuse an id after a REAL new analysis.
            # Keep capture versions separate: a cadence-skipped refresh must not
            # erase the earlier completed OCR image/evidence pair.
            key = (frame_id, evidence.captured_at if evidence is not None else None)
            bucket[key] = image
            bucket.move_to_end(key)
            while len(bucket) > self._max_frames:
                protected = set()
                for stage in ("detection", "ocr"):
                    ready = [(k, p) for k, p in bucket.items() if p.evidence is not None
                             and p.evidence.provenance is not None
                             and getattr(p.evidence.provenance, stage).status == "ok"]
                    if ready:
                        protected.add(max(ready, key=lambda item: item[1].evidence.captured_at)[0])
                victim = next((k for k in bucket if k not in protected), next(iter(bucket)))
                del bucket[victim]
            self._by_session.move_to_end(session_id)
            while len(self._by_session) > self._max_sessions:
                removed, _ = self._by_session.popitem(last=False)
                self._scene_floor.pop(removed, None)
                self._analysed.pop(removed, None)

    def recent_analysed(self, session_id: UUID) -> list[FrameEvidence]:
        with self._lock:
            return list(self._analysed.get(session_id, {}).values())

    def scene_floor(self, session_id: UUID) -> datetime | None:
        """Capture boundary after a substantial pixel change, not object identity."""
        with self._lock:
            return self._scene_floor.get(session_id)

    def get(self, session_id: UUID, frame_id: UUID, captured_at: datetime | None = None) -> FrameVlmImage | None:
        with self._lock:
            bucket = self._by_session.get(session_id)
            if bucket is None:
                return None
            if captured_at is not None:
                return bucket.get((frame_id, captured_at)) or bucket.get((frame_id, None))
            matches = [p for (fid, _), p in bucket.items() if fid == frame_id]
            return max(matches, key=lambda p: p.evidence.captured_at.timestamp() if p.evidence else float("-inf"),
                       default=None)

    def current_evidence(self, session_id: UUID) -> list[FrameEvidence]:
        with self._lock:
            return [image.evidence for image in self._by_session.get(session_id, {}).values()
                    if image.evidence is not None]

    def forget_session(self, session_id: UUID) -> int:
        with self._lock:
            bucket = self._by_session.pop(session_id, None)
            self._scene_floor.pop(session_id, None)
            self._analysed.pop(session_id, None)
            return len(bucket) if bucket is not None else 0


def _preview_only(evidence: FrameEvidence) -> bool:
    p = evidence.provenance
    return p is not None and p.detection.status == "skipped" and p.ocr.status == "skipped"


def _changed(a: FrameVlmImage, b: FrameVlmImage) -> bool:
    # Tiny RGB thumbnails are ephemeral and never logged. Conservative change
    # invalidation only; a low difference is NOT proof that objects are unchanged.
    from PIL import Image
    x = Image.frombytes("RGB", (a.width, a.height), a.rgb).resize((16, 16))
    y = Image.frombytes("RGB", (b.width, b.height), b.rgb).resize((16, 16))
    return sum(abs(i - j) for i, j in zip(x.tobytes(), y.tobytes())) / (768 * 255) > 0.25
