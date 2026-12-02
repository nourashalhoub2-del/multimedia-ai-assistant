"""In-memory session store (replaceable by PostgreSQL implementation)."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.schemas.evidence import FrameEvidence
from app.schemas.frames import FramePreview, FramesListResponse
from app.schemas.history import HistoryItem, HistoryListResponse
from app.schemas.questions import QuestionResponse


def _frame_sort_key(evidence: FrameEvidence) -> tuple[datetime, str]:
    """Newest first; tie-break by frame_id descending (string sort is stable for UUIDs)."""
    return (evidence.captured_at, str(evidence.frame_id))


def _encode_frame_cursor(evidence: FrameEvidence) -> str:
    return f"{evidence.captured_at.isoformat()}|{evidence.frame_id}"


def _decode_frame_cursor(cursor: str) -> tuple[datetime, UUID]:
    parts = cursor.split("|", 1)
    if len(parts) != 2:
        raise ValueError("invalid frame cursor")
    captured_at = datetime.fromisoformat(parts[0].replace("Z", "+00:00"))
    frame_id = UUID(parts[1])
    return captured_at, frame_id


def _history_sort_key(item: QuestionResponse) -> tuple[datetime, str]:
    return (item.created_at, str(item.answer_id))


def _encode_history_cursor(item: QuestionResponse) -> str:
    return f"{item.created_at.isoformat()}|{item.answer_id}"


def _decode_history_cursor(cursor: str) -> tuple[datetime, UUID]:
    parts = cursor.split("|", 1)
    if len(parts) != 2:
        raise ValueError("invalid history cursor")
    created_at = datetime.fromisoformat(parts[0].replace("Z", "+00:00"))
    answer_id = UUID(parts[1])
    return created_at, answer_id


def _evidence_to_preview(evidence: FrameEvidence) -> FramePreview:
    return FramePreview(
        frame_id=evidence.frame_id,
        captured_at=evidence.captured_at,
        quality_score=evidence.quality_score,
        ocr_preview=[line.text for line in evidence.ocr_lines],
        detection_preview=[d.label for d in evidence.detections],
    )


class SessionStore(Protocol):
    """Stable storage interface for question service (PostgreSQL later)."""

    def add_frame(self, evidence: FrameEvidence) -> None: ...

    def refresh_frame(self, evidence: FrameEvidence) -> bool:
        """Replace stored evidence for an existing frame. Returns whether it existed."""
        ...

    def list_frames(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> FramesListResponse: ...

    def list_recent_frame_evidence(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
    ) -> list[FrameEvidence]: ...

    def add_question_answer(self, record: QuestionResponse) -> None: ...

    def delete_frames(self, session_id: UUID) -> int:
        """Delete a session's derived frame evidence (never Q&A history). Returns count."""
        ...

    def list_history(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> HistoryListResponse: ...


class MemoryStore:
    """Session-isolated in-memory implementation of SessionStore."""

    def __init__(self, *, max_frames_per_session: int = 500) -> None:
        if max_frames_per_session < 1:
            raise ValueError("max_frames_per_session must be >= 1")
        self._max_frames = max_frames_per_session
        self._lock = threading.Lock()
        self._frames: dict[UUID, list[FrameEvidence]] = {}
        self._history: dict[UUID, list[QuestionResponse]] = {}
        self.evicted_frames = 0

    def add_frame(self, evidence: FrameEvidence) -> None:
        session_id = evidence.session_id
        with self._lock:
            frames = self._frames.setdefault(session_id, [])
            if any(f.frame_id == evidence.frame_id for f in frames):
                return  # idempotent retry (aligned with visual_observations ON CONFLICT)
            frames.append(evidence)
            frames.sort(key=_frame_sort_key, reverse=True)
            # Bounded per session: the OLDEST evidence is evicted first.
            while len(frames) > self._max_frames:
                frames.pop()
                self.evicted_frames += 1

    def refresh_frame(self, evidence: FrameEvidence) -> bool:
        with self._lock:
            frames = self._frames.get(evidence.session_id, [])
            for index, frame in enumerate(frames):
                if frame.frame_id == evidence.frame_id:
                    frames[index] = evidence
                    frames.sort(key=_frame_sort_key, reverse=True)
                    return True
        return False

    def delete_frames(self, session_id: UUID) -> int:
        with self._lock:
            return len(self._frames.pop(session_id, []))

    def list_frames(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> FramesListResponse:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        ordered = list(self._frames.get(session_id, []))
        if cursor is not None:
            cur_time, cur_id = _decode_frame_cursor(cursor)
            ordered = [
                f
                for f in ordered
                if (f.captured_at, str(f.frame_id)) < (cur_time, str(cur_id))
            ]
        page = ordered[:limit]
        next_cursor = None
        if len(ordered) > limit:
            last = page[-1]
            next_cursor = _encode_frame_cursor(last)
        return FramesListResponse(
            session_id=session_id,
            frames=[_evidence_to_preview(f) for f in page],
            next_cursor=next_cursor,
        )

    def list_recent_frame_evidence(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
    ) -> list[FrameEvidence]:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        return list(self._frames.get(session_id, []))[:limit]

    def add_question_answer(self, record: QuestionResponse) -> None:
        session_id = record.session_id
        items = self._history.setdefault(session_id, [])
        if any(h.answer_id == record.answer_id for h in items):
            return
        items.append(record)
        items.sort(key=_history_sort_key, reverse=True)

    def list_history(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> HistoryListResponse:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        ordered = list(self._history.get(session_id, []))
        if cursor is not None:
            cur_time, cur_id = _decode_history_cursor(cursor)
            ordered = [
                h
                for h in ordered
                if (h.created_at, str(h.answer_id)) < (cur_time, str(cur_id))
            ]
        page = ordered[:limit]
        next_cursor = None
        if len(ordered) > limit:
            last = page[-1]
            next_cursor = _encode_history_cursor(last)
        return HistoryListResponse(
            session_id=session_id,
            items=[HistoryItem.model_validate(h.model_dump()) for h in page],
            next_cursor=next_cursor,
        )
