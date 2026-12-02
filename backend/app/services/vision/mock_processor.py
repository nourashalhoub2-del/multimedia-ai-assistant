"""Mock vision processor for development without Member 2 pipeline."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from app.schemas.evidence import (
    BoundingBox,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
)


class MockVisionProcessor:
    """Deterministic mock: OCR/detections derived from session_id and payload length."""

    def process_frame(
        self,
        session_id: UUID,
        captured_at: datetime,
        image_bytes: bytes,
    ) -> FrameEvidence:
        seed = len(image_bytes) + session_id.int % 997
        show_exit = seed % 2 == 0
        ocr_lines: list[OcrLine] = []
        if show_exit:
            ocr_lines.append(
                OcrLine(
                    text="EXIT",
                    confidence=0.91,
                    language="en",
                    bbox=BoundingBox(
                        x_min=0.35,
                        y_min=0.10,
                        x_max=0.55,
                        y_max=0.18,
                    ),
                )
            )
        detections = [
            ObjectDetection(
                label="door",
                confidence=0.76,
                bbox=BoundingBox(
                    x_min=0.20,
                    y_min=0.05,
                    x_max=0.80,
                    y_max=0.95,
                ),
            )
        ]
        return FrameEvidence(
            frame_id=uuid4(),
            session_id=session_id,
            captured_at=captured_at,
            quality_score=0.82,
            ocr_lines=ocr_lines,
            detections=detections,
            storage_ref=None,
        )
