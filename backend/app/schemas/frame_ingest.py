"""Frame-ingestion response (docs/frame-ingestion-contract.md). Content-free by design
except for derived evidence (labels, OCR text) the owner is allowed to see."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.evidence import ObjectDetection, OcrLine

IngestStatus = Literal["complete", "partial", "unavailable", "duplicate"]


class FrameIngestResponse(BaseModel):
    request_id: str
    session_id: UUID
    status: IngestStatus = Field(
        description=(
            "complete: every configured step ran; partial: some step failed or is not "
            "configured; unavailable: nothing could analyse the frame (no evidence); "
            "duplicate: identical to a recent frame, not re-processed."
        )
    )
    frame_id: UUID | None = None
    stored: bool = False
    detection_status: str | None = None
    ocr_status: str | None = None
    detections: list[ObjectDetection] = Field(default_factory=list)
    ocr_lines: list[OcrLine] = Field(default_factory=list)
    quality_score: float | None = None
    issues: list[str] = Field(default_factory=list)
    quality_issues: list[str] = Field(default_factory=list)
    timings_ms: dict[str, float] = Field(default_factory=dict)

    @classmethod
    def from_outcome(cls, outcome, *, session_id: UUID, request_id: str) -> "FrameIngestResponse":
        ev = outcome.evidence
        return cls(
            request_id=request_id,
            session_id=session_id,
            status=outcome.status,
            frame_id=outcome.frame_id,
            stored=outcome.stored,
            detection_status=ev.provenance.detection.status if ev and ev.provenance else None,
            ocr_status=ev.provenance.ocr.status if ev and ev.provenance else None,
            detections=list(ev.detections) if ev else [],
            ocr_lines=list(ev.ocr_lines) if ev else [],
            quality_score=ev.quality_score if ev else None,
            issues=list(outcome.issues),
            quality_issues=list(outcome.quality_issues),
            timings_ms=dict(outcome.timings_ms),
        )
