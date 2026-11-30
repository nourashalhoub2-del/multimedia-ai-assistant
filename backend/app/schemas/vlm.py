"""VLM adapter input/output models (docs/vlm-adapter-design.md)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import (
    AnalysisStatus,
    EvidenceRef,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
    Uncertainty,
    UuidV4,
    _require_uuid_v4,
)
from app.schemas.questions import SupportedLanguage


class EvidenceFrame(BaseModel):
    """Adapter view of one retrieved frame (may include retrieval score)."""

    frame_id: UuidV4
    captured_at: datetime
    ocr_lines: list[OcrLine] = Field(default_factory=list)
    detections: list[ObjectDetection] = Field(default_factory=list)
    relevance_score: float | None = Field(default=None, ge=0.0, le=1.0)
    # None = unknown (legacy/mock evidence). "unavailable"/"failed" = not observed.
    ocr_status: AnalysisStatus | None = None
    detection_status: AnalysisStatus | None = None
    # Content-free capture-quality signals from the pipeline, e.g. "image_too_dark".
    quality_issues: list[str] = Field(default_factory=list)
    sharpness: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("frame_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("captured_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)

    @classmethod
    def from_frame_evidence(
        cls,
        evidence: FrameEvidence,
        *,
        relevance_score: float | None = None,
    ) -> EvidenceFrame:
        return cls(
            frame_id=evidence.frame_id,
            captured_at=evidence.captured_at,
            ocr_lines=list(evidence.ocr_lines),
            detections=list(evidence.detections),
            relevance_score=relevance_score,
            ocr_status=evidence.provenance.ocr.status if evidence.provenance else None,
            detection_status=(
                evidence.provenance.detection.status if evidence.provenance else None
            ),
            quality_issues=list(evidence.provenance.quality_issues) if evidence.provenance else [],
            sharpness=evidence.provenance.sharpness if evidence.provenance else None,
        )


class QuestionContext(BaseModel):
    session_id: UuidV4
    question_text: str = Field(min_length=1)
    language: SupportedLanguage
    evidence_frames: list[EvidenceFrame] = Field(default_factory=list)
    retrieval_notes: str | None = None
    # Frames found by full-session memory search for THIS question (subset of
    # evidence_frames). Providers keep them even beyond the recent-history window.
    retrieved_frame_ids: list[UUID] = Field(default_factory=list, max_length=50)

    @field_validator("session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)


class VlmAnswerDraft(BaseModel):
    answer_text: str
    language: SupportedLanguage
    uncertainty: Uncertainty
    evidence_refs: list[EvidenceRef]
    provider_name: str = "mock"
    used_fallback: bool = False
