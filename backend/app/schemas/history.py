"""History API types (docs/api-contract.md §4.4)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, field_validator

from app.schemas.evidence import UuidV4, _require_uuid_v4
from app.schemas.questions import QuestionResponse


class HistoryItem(QuestionResponse):
    """One past Q&A row (same shape as QuestionResponse)."""


class HistoryListResponse(BaseModel):
    session_id: UuidV4
    items: list[HistoryItem]
    next_cursor: str | None = None

    @field_validator("session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)
