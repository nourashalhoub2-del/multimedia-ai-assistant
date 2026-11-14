"""Hooks connecting session metadata TTL cleanup to derived-evidence deletion (task 66)."""

from __future__ import annotations

import logging
from uuid import UUID

from app.services.storage.evidence_purge import purge_derived_evidence_batch

logger = logging.getLogger(__name__)


def build_retention_after_run(
    *,
    store,
    memory,
    ingestion,
):
    """Return a cleanup ``after_run`` handler (never deletes Q&A history)."""

    def after_metadata_purge(purged_session_ids: tuple[UUID, ...]) -> None:
        if ingestion is not None:
            ingestion.sweep()
        if not purged_session_ids:
            return
        results = purge_derived_evidence_batch(
            purged_session_ids, store, memory, ingestion=None
        )
        incomplete = sum(1 for r in results if not r.complete)
        if incomplete:
            logger.error(
                "retention cleanup: incomplete derived purge for %d session(s)",
                incomplete,
            )

    return after_metadata_purge
