"""Shared test fixtures for evidence and sessions."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from app.schemas.evidence import (
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
)

SESSION_A = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")
SESSION_B = UUID("1c9e6679-7425-40de-944b-e07fc1f90ae8")
FRAME_1 = UUID("a1b2c3d4-e5f6-4780-8bcd-ef1234567890")
FRAME_2 = UUID("b2c3d4e5-f6a7-4781-8cde-f12345678901")
FRAME_3 = UUID("c3d4e5f6-a7b8-4782-8def-123456789012")

T0 = datetime(2026, 11, 5, 19, 30, 0, tzinfo=timezone.utc)
T1 = datetime(2026, 11, 5, 19, 30, 10, tzinfo=timezone.utc)
T2 = datetime(2026, 11, 5, 19, 30, 20, tzinfo=timezone.utc)


def sample_evidence(
    *,
    frame_id: UUID = FRAME_1,
    session_id: UUID = SESSION_A,
    captured_at: datetime = T1,
    ocr_text: str = "EXIT",
) -> FrameEvidence:
    return FrameEvidence(
        frame_id=frame_id,
        session_id=session_id,
        captured_at=captured_at,
        quality_score=0.82,
        ocr_lines=[
            OcrLine(
                text=ocr_text,
                confidence=0.9,
                bbox=BoundingBox(x_min=0.1, y_min=0.1, x_max=0.2, y_max=0.2),
            )
        ],
        detections=[
            ObjectDetection(
                label="door",
                confidence=0.75,
                bbox=BoundingBox(x_min=0.2, y_min=0.2, x_max=0.8, y_max=0.9),
            )
        ],
    )


def sample_pipeline_evidence(
    *,
    frame_id: UUID = FRAME_1,
    session_id: UUID = SESSION_A,
    captured_at: datetime | None = None,
    ocr_text: str = "EXIT",
) -> FrameEvidence:
    """Frame evidence with pipeline provenance and a recent ``captured_at`` (for grounding windows)."""
    when = captured_at or datetime.now(timezone.utc)
    ev = sample_evidence(
        frame_id=frame_id,
        session_id=session_id,
        captured_at=when,
        ocr_text=ocr_text,
    )
    return ev.model_copy(
        update={
            "provenance": EvidenceProvenance(
                pipeline_version="vision-pipeline/test",
                processed_width=64,
                processed_height=48,
                detection=AnalysisRun(provider="fake-detector", model_version="v1", status="ok"),
                ocr=AnalysisRun(provider="fake-ocr", model_version="v1", status="ok"),
            )
        }
    )
