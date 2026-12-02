"""PostgreSQL-backed ``SessionStore`` (migration 0006)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.schemas.evidence import FrameEvidence
from app.schemas.frames import FramesListResponse
from app.schemas.history import HistoryItem, HistoryListResponse
from app.schemas.questions import QuestionResponse
from app.services.memory.visual_memory import SqlConnection
from app.services.storage.memory_store import (
    _decode_frame_cursor,
    _decode_history_cursor,
    _encode_frame_cursor,
    _encode_history_cursor,
    _evidence_to_preview,
)

logger = logging.getLogger(__name__)

INSERT_FRAME = (
    "INSERT INTO session_store_frames (frame_id, session_id, captured_at, evidence_json) "
    "VALUES (%s, %s, %s, %s::jsonb) ON CONFLICT (frame_id) DO NOTHING"
)
REFRESH_FRAME = (
    "UPDATE session_store_frames SET captured_at = %s, evidence_json = %s::jsonb "
    "WHERE session_id = %s AND frame_id = %s AND captured_at <= %s AND captured_at > %s RETURNING frame_id"
)
TRIM_FRAMES = (
    "DELETE FROM session_store_frames AS f USING ("
    "  SELECT frame_id FROM session_store_frames "
    "  WHERE session_id = %s "
    "  ORDER BY captured_at DESC, frame_id DESC OFFSET %s"
    ") AS old WHERE f.frame_id = old.frame_id"
)
DELETE_FRAMES = "DELETE FROM session_store_frames WHERE session_id = %s RETURNING frame_id"

LIST_FRAMES = (
    "SELECT evidence_json FROM session_store_frames "
    "WHERE session_id = %s AND captured_at > %s AND (captured_at, frame_id) < (%s, %s) "
    "ORDER BY captured_at DESC, frame_id DESC LIMIT %s"
)
LIST_FRAMES_HEAD = (
    "SELECT evidence_json FROM session_store_frames "
    "WHERE session_id = %s AND captured_at > %s "
    "ORDER BY captured_at DESC, frame_id DESC LIMIT %s"
)

INSERT_QA = (
    "INSERT INTO session_qa_records (answer_id, session_id, created_at, record_json) "
    "VALUES (%s, %s, %s, %s::jsonb) ON CONFLICT (answer_id) DO NOTHING"
)
LIST_HISTORY = (
    "SELECT record_json FROM session_qa_records "
    "WHERE session_id = %s AND (created_at, answer_id) < (%s, %s) "
    "ORDER BY created_at DESC, answer_id DESC LIMIT %s"
)
LIST_HISTORY_HEAD = (
    "SELECT record_json FROM session_qa_records "
    "WHERE session_id = %s ORDER BY created_at DESC, answer_id DESC LIMIT %s"
)


def _parse_evidence(row: tuple) -> FrameEvidence:
    payload = row[0]
    if isinstance(payload, str):
        return FrameEvidence.model_validate_json(payload)
    return FrameEvidence.model_validate_json(json.dumps(payload))


def _parse_question(row: tuple) -> QuestionResponse:
    payload = row[0]
    if isinstance(payload, str):
        return QuestionResponse.model_validate_json(payload)
    return QuestionResponse.model_validate_json(json.dumps(payload))


class PostgresSessionStore:
    """Durable SessionStore: frame metadata JSON + Q&A records (session-scoped)."""

    def __init__(self, connection: SqlConnection, *, max_frames_per_session: int = 500,
                 retention: timedelta | None = None, clock: Callable[[], datetime] | None = None) -> None:
        if max_frames_per_session < 1:
            raise ValueError("max_frames_per_session must be >= 1")
        self._db = connection
        self._max_frames = max_frames_per_session
        self.evicted_frames = 0
        self._retention = retention
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _cutoff(self) -> datetime:
        return self._clock() - self._retention if self._retention is not None else datetime(1970, 1, 1, tzinfo=timezone.utc)

    def add_frame(self, evidence: FrameEvidence) -> None:
        if evidence.captured_at <= self._cutoff():
            return
        payload = evidence.model_dump_json()
        with self._db.transaction():
            self._db.execute(
                INSERT_FRAME,
                (evidence.frame_id, evidence.session_id, evidence.captured_at, payload),
            )
            removed = self._db.execute(TRIM_FRAMES, (evidence.session_id, self._max_frames))
            self.evicted_frames += len(removed)

    def refresh_frame(self, evidence: FrameEvidence) -> bool:
        if evidence.captured_at <= self._cutoff():
            return False
        with self._db.transaction():
            rows = self._db.execute(
                REFRESH_FRAME,
                (
                    evidence.captured_at,
                    evidence.model_dump_json(),
                    evidence.session_id,
                    evidence.frame_id,
                    evidence.captured_at,
                    self._cutoff(),
                ),
            )
        return bool(rows)

    def delete_frames(self, session_id: UUID) -> int:
        with self._db.transaction():
            rows = self._db.execute(DELETE_FRAMES, (session_id,))
        return len(rows)

    def list_frames(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> FramesListResponse:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        fetch = limit + 1
        if cursor is not None:
            cur_time, cur_id = _decode_frame_cursor(cursor)
            rows = self._db.execute(LIST_FRAMES, (session_id, self._cutoff(), cur_time, cur_id, fetch))
        else:
            rows = self._db.execute(LIST_FRAMES_HEAD, (session_id, self._cutoff(), fetch))
        evidence = [_parse_evidence(r) for r in rows]
        page = evidence[:limit]
        next_cursor = None
        if len(evidence) > limit and page:
            next_cursor = _encode_frame_cursor(page[-1])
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
        rows = self._db.execute(LIST_FRAMES_HEAD, (session_id, self._cutoff(), limit))
        return [_parse_evidence(r) for r in rows]

    def add_question_answer(self, record: QuestionResponse) -> None:
        payload = record.model_dump_json()
        with self._db.transaction():
            self._db.execute(
                INSERT_QA,
                (record.answer_id, record.session_id, record.created_at, payload),
            )

    def list_history(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
        cursor: str | None = None,
    ) -> HistoryListResponse:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        fetch = limit + 1
        if cursor is not None:
            cur_time, cur_id = _decode_history_cursor(cursor)
            rows = self._db.execute(LIST_HISTORY, (session_id, cur_time, cur_id, fetch))
        else:
            rows = self._db.execute(LIST_HISTORY_HEAD, (session_id, fetch))
        records = [_parse_question(r) for r in rows]
        page = records[:limit]
        next_cursor = None
        if len(records) > limit and page:
            next_cursor = _encode_history_cursor(page[-1])
        return HistoryListResponse(
            session_id=session_id,
            items=[HistoryItem.model_validate(h.model_dump()) for h in page],
            next_cursor=next_cursor,
        )
