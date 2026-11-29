"""Question API types (docs/api-contract.md §4.2)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import EvidenceRef, Uncertainty, UuidV4, _require_uuid_v4

SupportedLanguage = Literal["en", "fr", "ar"]


class QuestionCreate(BaseModel):
    session_id: UuidV4
    question_text: str = Field(min_length=1, max_length=500)
    language: SupportedLanguage
    client_request_id: UuidV4 | None = None

    @field_validator("session_id", "client_request_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID | None) -> UUID | None:
        if value is None:
            return None
        return _require_uuid_v4(value)


class QuestionResponse(BaseModel):
    answer_id: UuidV4
    session_id: UuidV4
    question_text: str
    answer_text: str
    language: SupportedLanguage
    uncertainty: Uncertainty
    evidence_refs: list[EvidenceRef]
    # None denotes legacy records with unrecorded provenance.
    answer_source: Literal["template", "generation", "formatted_generation", "verified_enrichment"] | None = None
    generation_status: Literal["not_requested", "attempted", "accepted", "partial_verified", "rejected", "fallback"] | None = None
    fallback_reason: str | None = None
    generation_eligibility_reason: str | None = None
    created_at: datetime

    @field_validator("answer_id", "session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("created_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)
