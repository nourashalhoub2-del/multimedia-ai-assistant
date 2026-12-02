"""Private, short-lived anonymized JPEGs bound to exact PostgreSQL evidence.

One optional background slot, no raw disk files and no unbounded image queue.
Each operation owns its connection; no inference/session connection is shared.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta

from app.core.datetime_utils import utc_now
from app.schemas.evidence import FrameEvidence
from app.services.vision.image_anonymizer import LocalImageAnonymizer

logger = logging.getLogger(__name__)
_CONSENT = (
    "SELECT consent_id, recorded_at, camera, image_storage FROM session_consent_records "
    "WHERE session_id = %s ORDER BY recorded_at DESC LIMIT 1"
)


@dataclass(frozen=True)
class RetainedImageSnapshot:
    jpeg: bytes
    evidence: FrameEvidence
    consent_id: object


class PrivateImageStorage:
    def __init__(self, connect, *, clock=utc_now, anonymizer=None):
        self._connect = connect
        self._clock = clock
        self._anonymizer = anonymizer or LocalImageAnonymizer()
        self._slot = threading.BoundedSemaphore(1)
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="private-images")
        self._counts = Counter()
        self._counts_lock = threading.Lock()

    def _count(self, reason):
        with self._counts_lock:
            self._counts[reason] += 1

    def metrics(self):
        # Fixed reason tokens only: no IDs, evidence, credentials or SQL text.
        with self._counts_lock:
            return dict(self._counts)

    @contextmanager
    def _transaction(self):
        db, conn = self._connect()
        try:
            conn.autocommit = True
            with db.transaction():
                yield db
        finally:
            conn.close()

    def _consent(self, db, session_id):
        # Same row lock as consent replacement/session end; prevents a write
        # crossing a completed revocation, including revoke-then-regrant races.
        rows = db.execute("SELECT expires_at, ended_at FROM assistant_sessions "
                          "WHERE session_id = %s FOR NO KEY UPDATE", (session_id,))
        if not rows or rows[0][1] is not None or rows[0][0] <= self._clock():
            return None
        rows = db.execute(_CONSENT, (session_id,))
        return rows[0] if rows and rows[0][2] and rows[0][3] else None

    def submit(self, evidence, preview):
        if preview is None:
            self._count("no_preview")
            return False
        if not self._slot.acquire(blocking=False):
            self._count("busy")
            return False
        try:
            # Snapshot: OCR enrichments must not mutate a queued capture.
            future = self._executor.submit(self.store, evidence.model_copy(deep=True), preview)
        except Exception:
            self._slot.release()
            self._count("submit_failed")
            return False
        self._count("submitted")
        future.add_done_callback(lambda _: self._slot.release())
        return True

    def store(self, evidence, preview):
        """Fail closed. Only the anonymizer's output ever reaches SQL."""
        try:
            now = self._clock()
            if not now - timedelta(seconds=180) < evidence.captured_at <= now:
                self._count("capture_expired_or_future")
                return False
            with self._transaction() as db:
                consent = self._consent(db, evidence.session_id)
            if consent is None:
                self._count("consent_or_session_denied")
                return False
            if evidence.captured_at < consent[1]:
                self._count("capture_before_consent")
                return False
            jpeg = self._anonymizer.anonymize(evidence, preview)
            if jpeg is None:
                self._count("anonymization_rejected")
                return False
            with self._transaction() as db:
                current = self._consent(db, evidence.session_id)
                if current is None or current[0] != consent[0]:
                    self._count("consent_changed")
                    return False
                # Row comparison makes refresh/enrichment races fail closed.
                now = self._clock()
                stored = bool(db.execute(
                    "UPDATE visual_observations SET anonymized_jpeg = %s "
                    "WHERE session_id = %s AND observation_id = %s AND captured_at = %s "
                    "AND evidence_json = %s::jsonb AND purge_after > %s AND captured_at > %s "
                    "AND NOT image_storage_blocked AND anonymized_jpeg IS NULL RETURNING observation_id",
                    (jpeg, evidence.session_id, evidence.frame_id, evidence.captured_at,
                     evidence.model_dump_json(), now, now-timedelta(seconds=180))))
            self._count("stored" if stored else "snapshot_or_retention_rejected")
            return stored
        except Exception as exc:
            self._count("lock_timeout" if isinstance(exc, TimeoutError) or
                        getattr(exc, "sqlstate", None) in {"55P03", "57014"} else "storage_error")
            logger.warning("private image storage skipped")  # no scene/error payload
            return False

    def read(self, session_id, observation_id, captured_at=None):
        snapshot = self.read_snapshot(session_id, observation_id, captured_at)
        return snapshot.jpeg if snapshot is not None else None

    def read_snapshot(self, session_id, observation_id, captured_at):
        """Same authorized read policy, including the exact persisted metadata.

        Callers enforce credential/role authorization before this session-scoped
        operation. Re-reading and comparing this snapshot detects consent and
        evidence changes without holding a SQL transaction across inference.
        """
        with self._transaction() as db:
            consent = self._consent(db, session_id)
            if consent is None:
                return None
            now = self._clock()
            rows = db.execute(
                "SELECT anonymized_jpeg, evidence_json FROM visual_observations "
                "WHERE session_id = %s AND observation_id = %s AND purge_after > %s "
                "AND captured_at > %s AND NOT image_storage_blocked AND anonymized_jpeg IS NOT NULL "
                "AND captured_at <= %s AND (%s::timestamptz IS NULL OR captured_at = %s)",
                (session_id, observation_id, now, now-timedelta(seconds=180), now, captured_at, captured_at))
            if not rows:
                return None
            payload = rows[0][1]
            evidence = (FrameEvidence.model_validate_json(payload) if isinstance(payload, str)
                        else FrameEvidence.model_validate(payload))
            if (evidence.session_id != session_id or evidence.frame_id != observation_id
                    or (captured_at is not None and evidence.captured_at != captured_at)):
                return None
            return RetainedImageSnapshot(bytes(rows[0][0]), evidence, consent[0])

    def diagnose_unavailable(self, session_id, *, observation_id=None, captured_at=None, since=None, until=None):
        """Authorized caller only; metadata reason tokens, never JPEGs or OCR.

        Does not make an unavailable image eligible or select another capture.
        Missing purged rows cannot retrospectively distinguish deletion/expiry.
        """
        with self._transaction() as db:
            if self._consent(db, session_id) is None:
                session = db.execute("SELECT expires_at, ended_at FROM assistant_sessions WHERE session_id = %s", (session_id,))
                if not session or session[0][1] is not None or session[0][0] <= self._clock():
                    return "historical_session_unavailable"
                consent = db.execute(_CONSENT, (session_id,))
                if not consent or not consent[0][2]:
                    return "historical_camera_consent_required"
                return "historical_image_consent_required"
            rows = db.execute(
                "SELECT captured_at, purge_after, image_storage_blocked, anonymized_jpeg IS NOT NULL, "
                "evidence_json#>'{provenance,quality_issues}', detection_status "
                "FROM visual_observations WHERE session_id = %s "
                "AND (%s::uuid IS NULL OR observation_id = %s) "
                "AND (%s::uuid IS NOT NULL OR captured_at < %s) "
                "ORDER BY captured_at DESC, observation_id DESC LIMIT 1",
                (session_id, observation_id, observation_id, observation_id, until or self._clock()))
        if not rows:
            return "historical_no_retained_observation"
        capture, expiry, blocked, has_jpeg, quality, detection_status = rows[0]
        now = self._clock()
        if expiry <= now or capture <= now-timedelta(seconds=180):
            return "historical_image_expired"
        if captured_at is not None and capture != captured_at:
            return "historical_capture_mismatch"
        if since is not None and capture < since:
            return "historical_outside_requested_window"
        if blocked:
            return "historical_image_deleted_or_blocked"
        if quality:
            return "historical_capture_quality_rejected"
        if detection_status != "ok":
            return "historical_detection_not_ok"
        if not has_jpeg:
            return "historical_jpeg_not_stored"
        return "historical_snapshot_unavailable"

    def delete(self, session_id, observation_id):
        with self._transaction() as db:
            db.execute("SELECT session_id FROM assistant_sessions WHERE session_id = %s FOR NO KEY UPDATE",
                       (session_id,))
            # Tombstone prevents an in-flight anonymizer restoring this image.
            db.execute("UPDATE visual_observations SET anonymized_jpeg = NULL, image_storage_blocked = true "
                       "WHERE session_id = %s AND observation_id = %s", (session_id, observation_id))

    def purge_expired(self, now):
        with self._transaction() as db:
            return len(db.execute(
                "UPDATE visual_observations o SET anonymized_jpeg = NULL "
                "WHERE o.anonymized_jpeg IS NOT NULL AND (o.purge_after <= %s OR o.captured_at <= %s "
                "OR EXISTS (SELECT 1 FROM assistant_sessions s WHERE s.session_id=o.session_id "
                "AND (s.ended_at IS NOT NULL OR s.expires_at <= %s))) RETURNING observation_id",
                (now, now-timedelta(seconds=180), now)))

    def close(self):
        self._executor.shutdown(wait=True, cancel_futures=True)
