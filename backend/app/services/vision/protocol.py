"""Vision pipeline port — production implementation provided by Member 2."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.schemas.evidence import FrameEvidence


class VisionProcessor(Protocol):
    def process_frame(
        self,
        session_id: UUID,
        captured_at: datetime,
        image_bytes: bytes,
    ) -> FrameEvidence:
        """Run vision pipeline on one frame and return structured evidence."""
        ...
