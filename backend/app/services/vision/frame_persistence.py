"""Task 24 — persist derived frame metadata after camera consent (no raw media).

Writes go to :class:`~app.services.memory.visual_memory.VisualMemory` (search /
retention) and :class:`~app.services.storage.memory_store.SessionStore` (frame list
and Q&A context). Validates session scope before any insert.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID

from app.schemas.evidence import FrameEvidence
from app.schemas.sessions import ConsentRecord
from app.services.memory.visual_memory import VisualMemory, VisualMemoryRefused
from app.services.storage.memory_store import SessionStore


def persist_frame_metadata(
    *,
    store: SessionStore,
    memory: VisualMemory,
    evidence: FrameEvidence,
    expected_session_id: UUID,
    consent: ConsentRecord,
    session_active: bool,
    retention: timedelta,
    now: datetime,
) -> bool:
    """Persist metadata only (detections, OCR, provenance, optional embedding).

    Returns ``True`` when metadata is available for the session after this call
    (including idempotent re-insert of the same ``frame_id``). Raises
    :class:`VisualMemoryRefused` when consent or evidence rules block persistence.
    Database errors from ``memory.record`` propagate to the caller.
    """
    if evidence.session_id != expected_session_id:
        raise VisualMemoryRefused("Frame evidence does not belong to this session.")
    memory.record(
        evidence,
        consent=consent,
        session_active=session_active,
        retention=retention,
        now=now,
    )
    store.add_frame(evidence)
    return True
