"""Vision pipeline ports.

Task 23 production path:
  :func:`app.services.vision.session_frame.process_session_frame` →
  :meth:`app.services.vision.pipeline.VisionPipeline.process_frame`.

:class:`MockVisionProcessor` remains a dev/test stub (Member 3) and does not
run real detection, OCR, or embeddings.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.schemas.evidence import FrameEvidence


class VisionProcessor(Protocol):
    """Legacy mock port (pre–Task 23). Prefer :class:`~app.services.vision.pipeline.VisionPipeline`."""

    def process_frame(
        self,
        session_id: UUID,
        captured_at: datetime,
        image_bytes: bytes,
    ) -> FrameEvidence:
        """Run vision pipeline on one frame and return structured evidence."""
        ...
