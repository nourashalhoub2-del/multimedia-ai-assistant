"""Session-scoped deletion of derived visual evidence (frames, visual memory, ingest state).

Q&A history is never deleted here (retention decision D9). Callers must inspect
``EvidencePurgeResult.complete`` before claiming evidence was fully removed.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.services.storage.memory_store import SessionStore

logger = logging.getLogger(__name__)

EvidenceLayer = Literal["ingestion", "frames", "visual_memory"]


@dataclass(frozen=True)
class EvidencePurgeResult:
    """Per-layer outcomes for one session purge (counts only; no session content)."""

    session_id: UUID
    ingestion_removed: int = 0
    frames_removed: int = 0
    visual_memory_removed: int = 0
    failed_layers: tuple[EvidenceLayer, ...] = ()

    @property
    def complete(self) -> bool:
        return not self.failed_layers

    def to_report(self) -> dict[str, object]:
        return {
            "complete": self.complete,
            "ingestion_removed": self.ingestion_removed,
            "frames_removed": self.frames_removed,
            "visual_memory_removed": self.visual_memory_removed,
            "failed_layers": list(self.failed_layers),
        }


def purge_derived_evidence(
    session_id: UUID,
    store: SessionStore,
    memory: object | None,
    ingestion: object | None,
) -> EvidencePurgeResult:
    """Delete derived evidence for one session. Idempotent; isolated per layer."""
    failed: list[EvidenceLayer] = []
    ingestion_removed = frames_removed = visual_removed = 0

    if ingestion is not None:
        try:
            ingestion_removed = int(ingestion.forget_session(session_id))
        except Exception as exc:  # noqa: BLE001
            failed.append("ingestion")
            logger.error(
                "evidence purge: ingestion step failed (%s) session purge incomplete",
                type(exc).__name__,
            )
    try:
        frames_removed = int(store.delete_frames(session_id))
    except Exception as exc:  # noqa: BLE001
        failed.append("frames")
        logger.error(
            "evidence purge: frame store step failed (%s) session purge incomplete",
            type(exc).__name__,
        )
    if memory is not None:
        try:
            visual_removed = int(memory.delete_session(session_id))
        except Exception as exc:  # noqa: BLE001
            failed.append("visual_memory")
            logger.error(
                "evidence purge: visual memory step failed (%s) session purge incomplete",
                type(exc).__name__,
            )
    return EvidencePurgeResult(
        session_id=session_id,
        ingestion_removed=ingestion_removed,
        frames_removed=frames_removed,
        visual_memory_removed=visual_removed,
        failed_layers=tuple(failed),
    )


def purge_derived_evidence_batch(
    session_ids: tuple[UUID, ...],
    store: SessionStore,
    memory: object | None,
    ingestion: object | None,
) -> list[EvidencePurgeResult]:
    """Purge many sessions; each session is isolated."""
    return [
        purge_derived_evidence(session_id, store, memory, ingestion)
        for session_id in session_ids
    ]
