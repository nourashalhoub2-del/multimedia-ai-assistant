"""Task 23 — unified ``process_frame`` entry for session-bound frames.

Workers and ``FrameIngestionService`` call :func:`process_session_frame` with
``session_id``, consent context, and raw image bytes. The pipeline returns
:class:`~app.services.vision.pipeline.VisionResult`; :class:`~app.schemas.evidence.FrameEvidence`
is in ``result.evidence`` when a step succeeded (never fabricated when nothing ran).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from app.schemas.sessions import ConsentRecord
from app.services.vision.pipeline import VisionPipeline, VisionResult

__all__ = ["process_session_frame"]


def process_session_frame(
    pipeline: VisionPipeline,
    *,
    session_id: UUID,
    consent: ConsentRecord,
    session_active: bool,
    captured_at: datetime,
    image_bytes: bytes,
    declared_mime: str | None = None,
    should_continue: Callable[[], bool] | None = None,
    run_ocr: bool = True,
    on_current_frame: Callable[[VisionResult], None] | None = None,
) -> VisionResult:
    """Single callable: session context + image bytes → structured pipeline result (Task 23)."""
    return pipeline.process_frame(
        session_id=session_id,
        consent=consent,
        session_active=session_active,
        captured_at=captured_at,
        image_bytes=image_bytes,
        declared_mime=declared_mime,
        should_continue=should_continue,
        run_ocr=run_ocr,
        **({"on_current_frame": on_current_frame} if on_current_frame is not None else {}),
    )
