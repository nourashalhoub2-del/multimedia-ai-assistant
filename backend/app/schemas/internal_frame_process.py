"""POST /api/v1/frames/process (docs/api-contract.md §4.5)."""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import FrameEvidence, UuidV4, _require_uuid_v4
from app.schemas.frame_ingest import IngestStatus


class InternalFrameProcessRequest(BaseModel):
    session_id: UuidV4
    captured_at: datetime
    image_base64: str = Field(min_length=4)
    content_type: Literal["image/jpeg", "image/png", "image/webp"] | None = Field(
        default=None,
        description="Optional MIME hint; sniffed bytes must match when set.",
    )

    @field_validator("session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("captured_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)

    @field_validator("image_base64", mode="before")
    @classmethod
    def normalize_base64(cls, value: str) -> str:
        raw = str(value).strip()
        if raw.startswith("data:") and "," in raw:
            raw = raw.split(",", 1)[1]
        return raw


def decode_internal_frame_image(data: str, *, max_bytes: int) -> bytes:
    try:
        out = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("image_base64 is not valid base64") from exc
    if len(out) == 0:
        raise ValueError("decoded image is empty")
    if len(out) > max_bytes:
        raise ValueError("decoded image exceeds the maximum size")
    return out


class InternalFrameProcessResponse(BaseModel):
    frame_id: UUID | None = None
    session_id: UUID
    status: IngestStatus
    stored: bool = False
    evidence: FrameEvidence | None = None

    @field_validator("session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)
