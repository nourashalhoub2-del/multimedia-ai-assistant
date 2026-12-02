"""Evidence and shared API types (docs/api-contract.md §2)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.datetime_utils import require_utc_aware


def _require_uuid_v4(value: UUID) -> UUID:
    if value.version != 4:
        raise ValueError("must be a UUID v4")
    return value


UuidV4 = Annotated[
    UUID,
    Field(description="RFC 4122 UUID version 4"),
]


class BoundingBox(BaseModel):
    x_min: float = Field(ge=0.0, le=1.0)
    y_min: float = Field(ge=0.0, le=1.0)
    x_max: float = Field(ge=0.0, le=1.0)
    y_max: float = Field(ge=0.0, le=1.0)
    coordinate_space: Literal["normalized_image"] = "normalized_image"

    @model_validator(mode="after")
    def check_bounds(self) -> BoundingBox:
        if self.x_min >= self.x_max or self.y_min >= self.y_max:
            raise ValueError("invalid bounding box: min must be less than max")
        return self


class OcrLine(BaseModel):
    text: str
    confidence: float = Field(ge=0.0, le=1.0)
    language: str | None = None
    bbox: BoundingBox


class ObjectDetection(BaseModel):
    label: str
    confidence: float = Field(ge=0.0, le=1.0)
    bbox: BoundingBox


AnalysisStatus = Literal["ok", "skipped", "unavailable", "failed"]


class AnalysisRun(BaseModel):
    """Whether one analysis step ran. ``skipped`` is an intentional cadence
    decision; ``unavailable``/``failed`` are provider or execution failures.
    None of those states may be read as 'nothing there'."""

    provider: str
    model_version: str | None = None
    status: AnalysisStatus
    min_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    # Optional (additive): wall-clock time of this step; never content.
    latency_ms: float | None = Field(default=None, ge=0.0)
    # Optional (additive): machine-readable reason when status != ok (e.g. "timeout").
    issue: str | None = None


class EvidenceProvenance(BaseModel):
    pipeline_version: str
    source: Literal["camera_frame"] = "camera_frame"
    processed_width: int = Field(ge=1)
    processed_height: int = Field(ge=1)
    detection: AnalysisRun
    ocr: AnalysisRun
    # Optional (additive): content-free capture-quality signals, e.g. "image_too_dark".
    quality_issues: list[str] = Field(default_factory=list)
    sharpness: float | None = Field(default=None, ge=0.0, le=1.0)
    # Optional (additive): pre-analysis enhancement applied to the OCR/detection copy,
    # e.g. "clahe+gamma", "unsharp" or "clahe+gamma+unsharp"; None = original frame.
    enhancement: str | None = Field(default=None, max_length=64)
    decoder: str | None = None
    embedding: AnalysisRun | None = None


class FrameEvidence(BaseModel):
    frame_id: UuidV4
    session_id: UuidV4
    captured_at: datetime
    quality_score: float | None = Field(default=None, ge=0.0, le=1.0)
    ocr_lines: list[OcrLine] = Field(default_factory=list)
    detections: list[ObjectDetection] = Field(default_factory=list)
    clip_embedding_id: str | None = None
    # In-memory / persistence only: L2-normalised OpenCLIP vector; never raw pixels.
    clip_embedding: list[float] | None = None
    storage_ref: str | None = None
    # Optional (additive): set by the real vision pipeline; None for legacy/mock data.
    provenance: EvidenceProvenance | None = None

    @field_validator("frame_id", "session_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("captured_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)


class EvidenceRef(BaseModel):
    frame_id: UuidV4
    captured_at: datetime
    relevance_score: float | None = Field(default=None, ge=0.0, le=1.0)
    ocr_snippets: list[str] | None = None
    detection_labels: list[str] | None = None
    thumbnail_url: str | None = None

    @field_validator("frame_id", mode="after")
    @classmethod
    def uuid_v4(cls, value: UUID) -> UUID:
        return _require_uuid_v4(value)

    @field_validator("captured_at", mode="after")
    @classmethod
    def utc_aware(cls, value: datetime) -> datetime:
        return require_utc_aware(value)


UncertaintyLevel = Literal["low", "medium", "high"]


class Uncertainty(BaseModel):
    level: UncertaintyLevel
    reason_code: str | None = None
    message: str
