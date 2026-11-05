"""Frame list API types (docs/api-contract.md §4.3)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import _require_uuid_v4, UuidV4


class FramePreview(BaseModel):
    frame_id: UuidV4
    captured_at: datetime
    quality_score: float | None = Field(default=None, ge=0.0, le=1.0)
    ocr_preview: list[str] = Field(default_factory=list)
    detection_preview: list[str] = Field(default_factory=list)

    @field_validator("frame_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("captured_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)


class FramesListResponse(BaseModel):
    session_id: UuidV4
    frames: list[FramePreview]
    next_cursor: str | None = None

    @field_validator("session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)
