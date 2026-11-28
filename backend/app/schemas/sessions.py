"""Session lifecycle, consent and credential types (docs/session-auth-contract.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import UuidV4, _require_uuid_v4

CredentialRole = Literal["owner", "viewer"]
SessionStatus = Literal["active", "ended", "expired"]


class ConsentInput(BaseModel):
    """Explicit, per-media-type consent captured by the mobile client.

    Every flag defaults to ``False``: consent is never assumed.
    """

    model_config = ConfigDict(extra="forbid")

    policy_version: str = Field(
        min_length=1,
        max_length=64,
        description="Version identifier of the consent text shown to the user.",
    )
    camera: bool = False
    microphone: bool = False
    live_stream: bool = False
    image_storage: bool = Field(
        default=False,
        description="Explicit revocable consent to store selected face-blurred still images for at most 180 seconds.",
    )
    media_persistence: bool = Field(
        default=False,
        description=(
            "Must be false. Media persistence stays disabled until the retention "
            "and deletion policy is approved."
        ),
    )

    @field_validator("media_persistence", mode="after")
    @classmethod
    def persistence_not_available(cls, value: bool) -> bool:
        if value:
            raise ValueError(
                "media persistence is not available until the retention and "
                "deletion policy is approved"
            )
        return value


class ConsentRecord(ConsentInput):
    recorded_at: datetime

    @field_validator("recorded_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)


class SessionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent: ConsentInput


class SessionCredential(BaseModel):
    """Opaque bearer credential. Returned exactly once; the server stores only a hash."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    role: CredentialRole
    credential_id: UuidV4
    expires_at: datetime

    @field_validator("credential_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("expires_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)


EvidenceLayer = Literal["ingestion", "frames", "visual_memory"]


class EvidencePurgeReport(BaseModel):
    """Outcome of deleting derived visual evidence for one session (never Q&A history)."""

    model_config = ConfigDict(extra="forbid")

    complete: bool
    ingestion_removed: int = 0
    frames_removed: int = 0
    visual_memory_removed: int = 0
    failed_layers: list[EvidenceLayer] = Field(default_factory=list)


class SessionResponse(BaseModel):
    session_id: UuidV4
    status: SessionStatus
    room_name: str
    created_at: datetime
    expires_at: datetime
    ended_at: datetime | None = None
    consent: ConsentRecord
    evidence_purge: EvidencePurgeReport | None = Field(
        default=None,
        description="Present when derived evidence was deleted in this request.",
    )

    @field_validator("session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("created_at", "expires_at", "ended_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return require_utc_aware(value)


class SessionCreateResponse(BaseModel):
    session: SessionResponse
    credential: SessionCredential


class ViewerGrantResponse(BaseModel):
    session_id: UuidV4
    credential: SessionCredential
