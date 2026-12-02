"""LiveKit token API types (docs/api-contract.md §4.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import UuidV4, _require_uuid_v4

LiveKitRole = Literal["publisher", "viewer", "operator"]


class LiveKitTokenCreate(BaseModel):
    session_id: UuidV4
    role: LiveKitRole
    # Optional since v0.2 (session-bound auth): the server derives the identity
    # and room. If supplied with a session credential they must match the
    # server-derived values or the request is rejected with 403.
    participant_identity: str | None = Field(default=None, min_length=1, max_length=256)
    room_name: str | None = Field(default=None, max_length=256)

    @field_validator("session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)


class LiveKitTokenResponse(BaseModel):
    token: str
    room_name: str
    livekit_url: str
    expires_at: datetime

    @field_validator("expires_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)
