"""Session-scoped visual memory: derived evidence only (labels, OCR text, provenance).

Two implementations of one contract:
  * ``InMemoryVisualMemory``: default; thread-safe; bounded per session.
  * ``PostgresVisualMemory``: SQL for migration 0004 over a minimal connection
    port. Parameterised queries only; every read/delete is filtered by
    session_id; each write is one transaction; writes are idempotent
    (observation_id = frame_id, ON CONFLICT DO NOTHING).
    PostgreSQL refresh replaces the complete derived evidence atomically.
    Expiry is anchored to capture time and enforced before ranking/pagination.

Rules enforced by both:
  * only evidence produced by the real pipeline (with provenance) is recorded;
  * recording requires camera consent on an active session;
  * raw frames are never accepted (``storage_ref`` must be None);
  * search never crosses sessions and returns provenance with every hit.
"""

from __future__ import annotations

import threading
import json
from collections.abc import Callable
from collections import OrderedDict
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal, Protocol
from uuid import UUID, uuid4

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import (
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
)
from app.schemas.sessions import ConsentRecord
from app.services.vision.embeddings.similarity import cosine_distance
from app.services.vision.embeddings.validation import (
    InvalidEmbeddingVector,
    format_pgvector,
    validate_embedding_vector,
)
from app.services.memory.query import (
    ObservationPage,
    ObservationQuery,
    encode_cursor,
    matches,
    paginate,
)


class VisualMemoryRefused(PermissionError):
    pass


@dataclass(frozen=True)
class MemoryHit:
    frame_id: UUID
    captured_at: datetime
    kind: Literal["object", "text"]
    value: str
    confidence: float
    provider: str
    model_version: str | None


@dataclass(frozen=True)
class SimilarityHit:
    frame_id: UUID
    captured_at: datetime
    distance: float
    embedding_provider: str | None
    embedding_model_version: str | None


def _check_recordable(evidence: FrameEvidence, consent: ConsentRecord, session_active: bool) -> None:
    if not session_active or not consent.camera:
        raise VisualMemoryRefused("Camera consent on an active session is required.")
    if consent.media_persistence:
        raise VisualMemoryRefused("Media persistence is not supported.")
    if evidence.provenance is None:
        raise VisualMemoryRefused("Only pipeline evidence with provenance can be recorded.")
    if evidence.storage_ref is not None:
        raise VisualMemoryRefused("Raw frame references are never stored.")


def _hits(evidence: FrameEvidence) -> list[MemoryHit]:
    p = evidence.provenance
    assert p is not None
    hits = [
        MemoryHit(evidence.frame_id, evidence.captured_at, "object", d.label, d.confidence, p.detection.provider, p.detection.model_version)
        for d in evidence.detections
    ]
    hits += [
        MemoryHit(evidence.frame_id, evidence.captured_at, "text", line.text, line.confidence, p.ocr.provider, p.ocr.model_version)
        for line in evidence.ocr_lines
    ]
    return hits


def _matches(hit: MemoryHit, query: str) -> bool:
    q = query.casefold().strip()
    return hit.value.casefold() == q if hit.kind == "object" else q in hit.value.casefold()


# Wide sentinel bounds for optional time filters (same as PostgreSQL queries).
_MIN_TIME = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MAX_TIME = datetime(9999, 1, 1, tzinfo=timezone.utc)


class VisualMemory(Protocol):
    def record(self, evidence: FrameEvidence, *, consent: ConsentRecord, session_active: bool, retention: timedelta, now: datetime) -> bool:
        """True if newly stored, False if this frame was already stored (idempotent)."""
        ...

    def refresh(self, evidence: FrameEvidence, *, retention: timedelta, now: datetime) -> bool:
        """Replace an existing observation and extend its derived-data retention."""
        ...

    def search(self, session_id: UUID, query: str, *, limit: int = 20) -> list[MemoryHit]: ...

    def search_similar(
        self,
        session_id: UUID,
        query_vector: list[float],
        *,
        limit: int = 20,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[SimilarityHit]:
        """Rank one session's observations within ``since <= captured_at < until``.

        Omitted bounds leave that side open. Supplied bounds must be timezone-aware.
        """
        ...

    def fetch_observations(self, session_id: UUID, frame_ids: list[UUID]) -> list[FrameEvidence]:
        """Load observations by id within one session only."""
        ...

    def recent(
        self,
        session_id: UUID,
        *,
        limit: int = 20,
        since: datetime | None = None,
        before: datetime | None = None,
    ) -> list[FrameEvidence]:
        """Newest first, within ``since <= captured_at < before``. Use the last item's
        ``captured_at`` as the next ``before`` for keyset pagination."""
        ...

    def query(self, session_id: UUID, query: ObservationQuery) -> ObservationPage:
        """Search the WHOLE session (not just recent frames): label/text/time filters,
        either order, stable keyset pagination. Never crosses sessions."""
        ...

    def delete_session(self, session_id: UUID) -> int: ...

    def purge_expired(self, now: datetime) -> int: ...


class InMemoryVisualMemory:
    def __init__(self, *, max_frames_per_session: int = 500) -> None:
        if max_frames_per_session < 1:
            raise ValueError("max_frames_per_session must be >= 1")
        self._max = max_frames_per_session
        self._lock = threading.Lock()
        self._sessions: dict[UUID, OrderedDict[UUID, tuple[FrameEvidence, datetime]]] = {}
        self.evicted = 0

    def record(self, evidence, *, consent, session_active, retention, now) -> bool:
        _check_recordable(evidence, consent, session_active)
        if retention <= timedelta(0):
            raise ValueError("retention must be positive")
        with self._lock:
            frames = self._sessions.setdefault(evidence.session_id, OrderedDict())
            if evidence.frame_id in frames:
                return False
            frames[evidence.frame_id] = (evidence, now + retention)
            while len(frames) > self._max:
                frames.popitem(last=False)
                self.evicted += 1
            return True

    def refresh(self, evidence, *, retention, now) -> bool:
        if retention <= timedelta(0):
            raise ValueError("retention must be positive")
        with self._lock:
            frames = self._sessions.get(evidence.session_id)
            if frames is None or evidence.frame_id not in frames:
                return False
            frames[evidence.frame_id] = (evidence, now + retention)
            frames.move_to_end(evidence.frame_id)
            return True

    def _frames(self, session_id: UUID) -> list[FrameEvidence]:
        with self._lock:
            items = list(self._sessions.get(session_id, {}).values())
        return sorted((e for e, _ in items), key=lambda e: (e.captured_at, str(e.frame_id)), reverse=True)

    def search(self, session_id, query, *, limit=20) -> list[MemoryHit]:
        if not query.strip() or limit < 1:
            return []
        hits = [h for e in self._frames(session_id) for h in _hits(e) if _matches(h, query)]
        return hits[: min(limit, 100)]

    def fetch_observations(self, session_id, frame_ids: list[UUID]) -> list[FrameEvidence]:
        if not frame_ids:
            return []
        want = {fid for fid in frame_ids if isinstance(fid, UUID)}
        return [f for f in self._frames(session_id) if f.frame_id in want and f.session_id == session_id]

    def search_similar(
        self,
        session_id,
        query_vector,
        *,
        limit=20,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[SimilarityHit]:
        if limit < 1:
            return []
        since = require_utc_aware(since) if since is not None else None
        until = require_utc_aware(until) if until is not None else None
        query = validate_embedding_vector(query_vector, dimensions=len(query_vector))
        ranked: list[SimilarityHit] = []
        for ev in self._frames(session_id):
            if ev.clip_embedding is None or ev.session_id != session_id:
                continue
            if (since is not None and ev.captured_at < since) or (until is not None and ev.captured_at >= until):
                continue
            try:
                validate_embedding_vector(ev.clip_embedding, dimensions=len(query))
                dist = cosine_distance(query, ev.clip_embedding)
            except (InvalidEmbeddingVector, ValueError):
                continue
            prov = ev.provenance
            emb = prov.embedding if prov is not None else None
            ranked.append(
                SimilarityHit(
                    ev.frame_id,
                    ev.captured_at,
                    dist,
                    emb.provider if emb is not None else None,
                    emb.model_version if emb is not None else None,
                )
            )
        ranked.sort(key=lambda h: (h.distance, str(h.frame_id)))
        return ranked[: min(limit, 100)]

    def recent(self, session_id, *, limit=20, since=None, before=None) -> list[FrameEvidence]:
        frames = [
            f for f in self._frames(session_id)
            if (since is None or f.captured_at >= since) and (before is None or f.captured_at < before)
        ]
        return frames[: max(0, min(limit, 100))]

    def query(self, session_id, query) -> ObservationPage:
        if query.stored_images_only:
            return ObservationPage()
        with self._lock:
            items = [e for e, _ in self._sessions.get(session_id, {}).values()]
        return paginate([e for e in items if matches(e, query)], query)

    def delete_session(self, session_id) -> int:
        with self._lock:
            return len(self._sessions.pop(session_id, {}))

    def purge_expired(self, now) -> int:
        removed = 0
        with self._lock:
            for frames in self._sessions.values():
                for frame_id in [fid for fid, (_, purge_after) in frames.items() if purge_after <= now]:
                    del frames[frame_id]
                    removed += 1
        return removed


# ----- PostgreSQL ----------------------------------------------------------------------


class SqlConnection(Protocol):
    """Minimal DB-API-style port (psycopg 3 placeholder style ``%s``)."""

    def execute(self, sql: str, params: tuple = ()) -> list[tuple]: ...

    def transaction(self) -> AbstractContextManager[None]: ...


INSERT_OBSERVATION = (
    "INSERT INTO visual_observations (observation_id, session_id, captured_at, recorded_at, purge_after, "
    "pipeline_version, processed_width, processed_height, detection_status, ocr_status, ocr_cadence_skipped, "
    "clip_embedding, embedding_provider, embedding_model_version, evidence_json) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector, %s, %s, %s::jsonb) "
    "ON CONFLICT (observation_id) DO NOTHING RETURNING observation_id"
)
INSERT_DETECTION = (
    "INSERT INTO observation_detections (detection_id, observation_id, session_id, label, confidence, "
    "x_min, y_min, x_max, y_max, provider, model_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)
INSERT_OCR = (
    "INSERT INTO observation_ocr_lines (ocr_line_id, observation_id, session_id, line_text, text_language, confidence, "
    "x_min, y_min, x_max, y_max, provider, model_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)
SEARCH_SIMILAR = (
    "SELECT observation_id, captured_at, clip_embedding <=> %s::vector AS distance, "
    "embedding_provider, embedding_model_version "
    "FROM visual_observations "
    "WHERE session_id = %s AND clip_embedding IS NOT NULL "
    "AND purge_after > %s AND captured_at > %s "
    "AND (%s::timestamptz IS NULL OR captured_at >= %s) "
    "AND (%s::timestamptz IS NULL OR captured_at < %s) "
    "ORDER BY clip_embedding <=> %s::vector, observation_id "
    "LIMIT %s"
)
SEARCH = (
    "SELECT o.observation_id, o.captured_at, 'object', d.label, d.confidence, d.provider, d.model_version "
    "FROM observation_detections d JOIN visual_observations o ON o.observation_id = d.observation_id "
    "WHERE d.session_id = %s AND o.session_id = %s AND lower(d.label) = lower(%s) "
    "AND o.purge_after > %s AND o.captured_at > %s "
    "UNION ALL "
    "SELECT o.observation_id, o.captured_at, 'text', t.line_text, t.confidence, t.provider, t.model_version "
    "FROM observation_ocr_lines t JOIN visual_observations o ON o.observation_id = t.observation_id "
    "WHERE t.session_id = %s AND o.session_id = %s AND t.line_text ILIKE %s ESCAPE '\\' "
    "AND o.purge_after > %s AND o.captured_at > %s "
    "ORDER BY 2 DESC LIMIT %s"
)
FETCH_OBSERVATIONS_BY_ID = (
    "SELECT observation_id, captured_at, pipeline_version, processed_width, processed_height, "
    "detection_status, ocr_status, ocr_cadence_skipped, evidence_json, clip_embedding::text, embedding_provider, embedding_model_version FROM visual_observations "
    "WHERE session_id = %s AND observation_id = ANY(%s) AND purge_after > %s AND captured_at > %s ORDER BY captured_at DESC"
)
RECENT_OBSERVATIONS = (
    "SELECT observation_id, captured_at, pipeline_version, processed_width, processed_height, "
    "detection_status, ocr_status, ocr_cadence_skipped, evidence_json, clip_embedding::text, embedding_provider, embedding_model_version FROM visual_observations "
    "WHERE session_id = %s AND captured_at >= %s AND captured_at < %s "
    "AND purge_after > %s AND captured_at > %s "
    "ORDER BY captured_at DESC, observation_id DESC LIMIT %s"
)
RECENT_DETECTIONS = (
    "SELECT observation_id, label, confidence, x_min, y_min, x_max, y_max, provider, model_version "
    "FROM observation_detections WHERE session_id = %s AND observation_id = ANY(%s) "
    "ORDER BY observation_id, confidence DESC"
)
RECENT_OCR = (
    "SELECT observation_id, line_text, text_language, confidence, x_min, y_min, x_max, y_max, provider, model_version "
    "FROM observation_ocr_lines WHERE session_id = %s AND observation_id = ANY(%s) "
    "ORDER BY observation_id, y_min, x_min"
)
# Full-session search. Two fixed statements (one per direction); optional filters
# use "IS NULL OR" so the SQL text never changes with the input. Labels are
# stored lowercase-normalised by the pipeline, so equality uses the
# (session_id, label) index.
_IMAGE_AVAILABLE = (
    "o.anonymized_jpeg IS NOT NULL AND NOT o.image_storage_blocked "
    "AND o.captured_at > %s AND EXISTS (SELECT 1 FROM assistant_sessions s "
    "WHERE s.session_id=o.session_id AND s.ended_at IS NULL AND s.expires_at > %s) "
    "AND COALESCE((SELECT c.camera AND c.image_storage FROM session_consent_records c "
    "WHERE c.session_id=o.session_id ORDER BY c.recorded_at DESC LIMIT 1), false)"
)
_QUERY_TEMPLATE = (
    "SELECT o.observation_id, o.captured_at, o.pipeline_version, o.processed_width, o.processed_height, "
    "o.detection_status, o.ocr_status, o.ocr_cadence_skipped, o.evidence_json, o.clip_embedding::text, o.embedding_provider, o.embedding_model_version, (" + _IMAGE_AVAILABLE + ") AS has_stored_image FROM visual_observations o "
    "WHERE o.session_id = %s AND o.captured_at >= %s AND o.captured_at < %s "
    "AND o.purge_after > %s AND o.captured_at > %s "
    "AND (%s::text[] IS NULL OR EXISTS (SELECT 1 FROM observation_detections d "
    "WHERE d.session_id = %s AND d.observation_id = o.observation_id AND d.label = ANY(%s::text[]))) "
    "AND (%s::text IS NULL OR EXISTS (SELECT 1 FROM observation_ocr_lines t "
    "WHERE t.session_id = %s AND t.observation_id = o.observation_id AND t.line_text ILIKE %s ESCAPE '\\')) "
    "AND (NOT %s OR EXISTS (SELECT 1 FROM observation_ocr_lines t "
    "WHERE t.session_id = %s AND t.observation_id = o.observation_id AND btrim(t.line_text) <> '')) "
    "AND (o.captured_at, o.observation_id) {cmp} (%s, %s) "
    "ORDER BY o.captured_at {dir}, o.observation_id {dir} LIMIT %s"
)
QUERY_DESC = _QUERY_TEMPLATE.format(cmp="<", dir="DESC")
QUERY_ASC = _QUERY_TEMPLATE.format(cmp=">", dir="ASC")
_MIN_UUID = UUID(int=0)
_MAX_UUID = UUID(int=(1 << 128) - 1)
DELETE_SESSION = "DELETE FROM visual_observations WHERE session_id = %s"
PURGE_EXPIRED = "DELETE FROM visual_observations WHERE purge_after <= %s OR captured_at <= %s"
REFRESH_OBSERVATION = (
    "UPDATE visual_observations SET "
    "purge_after = CASE WHEN captured_at = %s THEN LEAST(purge_after, %s) ELSE %s END, "
    "captured_at = %s, pipeline_version = %s, processed_width = %s, processed_height = %s, "
    "detection_status = %s, ocr_status = %s, ocr_cadence_skipped = %s, "
    "clip_embedding = %s::vector, embedding_provider = %s, embedding_model_version = %s, evidence_json = %s::jsonb, "
    "anonymized_jpeg = NULL "
    "WHERE session_id = %s AND observation_id = %s AND captured_at <= %s "
    "AND purge_after > %s AND captured_at > %s RETURNING observation_id"
)


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class PostgresVisualMemory:
    def __init__(self, connection: SqlConnection, *, clock: Callable[[], datetime] | None = None,
                 retention: timedelta | None = None) -> None:
        self._db = connection
        if retention is not None and retention <= timedelta(0):
            raise ValueError("retention must be positive")
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._retention = retention

    def _cutoff(self, now: datetime) -> datetime:
        return now - self._retention if self._retention is not None else _MIN_TIME

    def record(self, evidence, *, consent, session_active, retention, now) -> bool:
        _check_recordable(evidence, consent, session_active)
        if retention <= timedelta(0):
            raise ValueError("retention must be positive")
        retention = min(retention, self._retention) if self._retention is not None else retention
        if evidence.captured_at + retention <= now:
            return False
        p = evidence.provenance
        emb = p.embedding
        vector_param = None
        emb_provider = None
        emb_version = None
        if evidence.clip_embedding is not None:
            dims = len(evidence.clip_embedding)
            validate_embedding_vector(evidence.clip_embedding, dimensions=dims)
            vector_param = format_pgvector(evidence.clip_embedding)
            if emb is not None and emb.status == "ok":
                emb_provider = emb.provider
                emb_version = emb.model_version
        with self._db.transaction():
            inserted = self._db.execute(
                INSERT_OBSERVATION,
                (
                    evidence.frame_id,
                    evidence.session_id,
                    evidence.captured_at,
                    now,
                    evidence.captured_at + retention,
                    p.pipeline_version,
                    p.processed_width,
                    p.processed_height,
                    p.detection.status,
                    "unavailable" if p.ocr.status == "skipped" else p.ocr.status,
                    p.ocr.status == "skipped",
                    vector_param,
                    emb_provider,
                    emb_version,
                    evidence.model_dump_json(),
                ),
            )
            if not inserted:
                return False  # already recorded: children were written in that transaction
            for d in evidence.detections:
                self._db.execute(
                    INSERT_DETECTION,
                    (uuid4(), evidence.frame_id, evidence.session_id, d.label, d.confidence,
                     d.bbox.x_min, d.bbox.y_min, d.bbox.x_max, d.bbox.y_max, p.detection.provider, p.detection.model_version),
                )
            for line in evidence.ocr_lines:
                self._db.execute(
                    INSERT_OCR,
                    (uuid4(), evidence.frame_id, evidence.session_id, line.text, line.language, line.confidence,
                     line.bbox.x_min, line.bbox.y_min, line.bbox.x_max, line.bbox.y_max, p.ocr.provider, p.ocr.model_version),
                )
        return True

    def refresh(self, evidence, *, retention, now) -> bool:
        if retention <= timedelta(0):
            raise ValueError("retention must be positive")
        retention = min(retention, self._retention) if self._retention is not None else retention
        if evidence.provenance is None or evidence.storage_ref is not None:
            raise VisualMemoryRefused("Only derived pipeline evidence can be refreshed.")
        expires = evidence.captured_at + retention
        if expires <= now:
            return False
        p = evidence.provenance
        vector = None
        if evidence.clip_embedding is not None:
            validate_embedding_vector(evidence.clip_embedding, dimensions=len(evidence.clip_embedding))
            vector = format_pgvector(evidence.clip_embedding)
        emb = p.embedding
        with self._db.transaction():
            rows = self._db.execute(
                REFRESH_OBSERVATION,
                (evidence.captured_at, expires, expires, evidence.captured_at,
                 p.pipeline_version, p.processed_width, p.processed_height, p.detection.status,
                 "unavailable" if p.ocr.status == "skipped" else p.ocr.status, p.ocr.status == "skipped",
                 vector, emb.provider if vector is not None and emb and emb.status == "ok" else None,
                 emb.model_version if vector is not None and emb and emb.status == "ok" else None,
                 evidence.model_dump_json(), evidence.session_id, evidence.frame_id,
                 evidence.captured_at, now, self._cutoff(now)),
            )
            if not rows:
                return False
            for table in ("observation_detections", "observation_ocr_lines"):
                self._db.execute(
                    f"DELETE FROM {table} WHERE session_id = %s AND observation_id = %s",
                    (evidence.session_id, evidence.frame_id),
                )
            for d in evidence.detections:
                self._db.execute(INSERT_DETECTION,
                    (uuid4(), evidence.frame_id, evidence.session_id, d.label, d.confidence,
                     d.bbox.x_min, d.bbox.y_min, d.bbox.x_max, d.bbox.y_max, p.detection.provider, p.detection.model_version))
            for line in evidence.ocr_lines:
                self._db.execute(INSERT_OCR,
                    (uuid4(), evidence.frame_id, evidence.session_id, line.text, line.language, line.confidence,
                     line.bbox.x_min, line.bbox.y_min, line.bbox.x_max, line.bbox.y_max, p.ocr.provider, p.ocr.model_version))
        return bool(rows)

    def search(self, session_id, query, *, limit=20) -> list[MemoryHit]:
        q = query.strip()
        if not q or limit < 1:
            return []
        now = self._clock()
        cutoff = self._cutoff(now)
        rows = self._db.execute(
            SEARCH, (session_id, session_id, q, now, cutoff, session_id, session_id, f"%{escape_like(q)}%", now, cutoff, min(limit, 100))
        )
        return [MemoryHit(UUID(str(r[0])), r[1], r[2], r[3], float(r[4]), r[5], r[6]) for r in rows]

    def fetch_observations(self, session_id, frame_ids: list[UUID]) -> list[FrameEvidence]:
        if not frame_ids:
            return []
        now = self._clock()
        observations = self._db.execute(
            FETCH_OBSERVATIONS_BY_ID, (session_id, [str(fid) for fid in frame_ids], now, self._cutoff(now))
        )
        return self._rebuild(session_id, observations)

    def search_similar(
        self,
        session_id,
        query_vector,
        *,
        limit=20,
        since: datetime | None = None,
        until: datetime | None = None,
    ) -> list[SimilarityHit]:
        if limit < 1:
            return []
        since = require_utc_aware(since) if since is not None else None
        until = require_utc_aware(until) if until is not None else None
        query = validate_embedding_vector(query_vector, dimensions=len(query_vector))
        literal = format_pgvector(query)
        now = self._clock()
        rows = self._db.execute(
            SEARCH_SIMILAR, (literal, session_id, now, self._cutoff(now), since, since, until, until, literal, min(limit, 100))
        )
        return [
            SimilarityHit(
                UUID(str(r[0])),
                r[1],
                float(r[2]),
                r[3],
                r[4],
            )
            for r in rows
        ]

    def recent(self, session_id, *, limit=20, since=None, before=None) -> list[FrameEvidence]:
        """Rebuild evidence from rows. Every query is filtered by session_id.

        Schema limitation: the provider name of a step is stored per detection/OCR
        row, so a step that ran but found nothing comes back as provider "unknown".
        """
        limit = max(0, min(limit, 100))
        if limit == 0:
            return []
        now = self._clock()
        observations = self._db.execute(
            RECENT_OBSERVATIONS, (session_id, since or _MIN_TIME, before or _MAX_TIME, now, self._cutoff(now), limit)
        )
        return self._rebuild(session_id, observations)

    def query(self, session_id, query) -> ObservationPage:
        desc = query.order == "desc"
        after = query.after()
        if after is None:
            after = (_MAX_TIME, _MAX_UUID) if desc else (_MIN_TIME, _MIN_UUID)
        labels = list(query.labels) or None
        text = f"%{escape_like(query.text)}%" if query.text else None
        now = self._clock()
        rows = self._db.execute(
            (QUERY_DESC if desc else QUERY_ASC).replace(
                "AND (o.captured_at, o.observation_id)",
                ("AND (" + _IMAGE_AVAILABLE + ") " if query.stored_images_only else "")
                + "AND (o.captured_at, o.observation_id)"),
            (
                now - timedelta(seconds=180), now,
                session_id, query.since or _MIN_TIME, query.until or _MAX_TIME,
                now, self._cutoff(now),
                labels, session_id, labels,
                query.text, session_id, text,
                query.has_text, session_id,
                *((now - timedelta(seconds=180), now) if query.stored_images_only else ()),
                after[0], after[1],
                query.limit + 1,
            ),
        )
        has_more = len(rows) > query.limit
        page = self._rebuild(session_id, rows[: query.limit])
        from app.services.questions.history_trace import postgres_query
        postgres_query(self, session_id, query, now, after, rows, page)
        next_cursor = None
        if has_more and page:
            last = page[-1]
            next_cursor = encode_cursor(last.captured_at, last.frame_id, query.order)
        return ObservationPage(observations=page, next_cursor=next_cursor, stored_image_ids=frozenset(
            UUID(str(r[0])) for r in rows[:query.limit] if len(r) > 12 and r[12]))

    def _rebuild(self, session_id, observations) -> list[FrameEvidence]:
        if not observations:
            return []
        ids = [UUID(str(row[0])) for row in observations]
        dets: dict[UUID, list[tuple]] = {}
        for row in self._db.execute(RECENT_DETECTIONS, (session_id, ids)):
            dets.setdefault(UUID(str(row[0])), []).append(row)
        ocr: dict[UUID, list[tuple]] = {}
        for row in self._db.execute(RECENT_OCR, (session_id, ids)):
            ocr.setdefault(UUID(str(row[0])), []).append(row)
        frames = []
        for observation in observations:
            if len(observation) > 8 and observation[8] is not None:
                payload = observation[8]
                frame = FrameEvidence.model_validate_json(payload if isinstance(payload, str) else json.dumps(payload))
                if (frame.session_id == session_id and frame.frame_id == UUID(str(observation[0]))
                        and frame.captured_at == observation[1]):
                    frames.append(frame)
                else:
                    from app.services.questions.history_trace import emit
                    emit("rebuild_rejection", session_id=session_id, frame_id=str(observation[0]),
                        captured_at=observation[1], reason="payload_identity_mismatch",
                        session_matches=frame.session_id == session_id,
                        frame_id_matches=frame.frame_id == UUID(str(observation[0])),
                        capture_matches=frame.captured_at == observation[1])
                continue
            # Seven-column rows are accepted for rolling upgrades and older
            # test doubles; migrated databases return the eighth skip flag.
            obs_id, captured_at, version, width, height, det_status, ocr_status, *extra = observation
            ocr_skipped = bool(extra[0]) if extra else False
            oid = UUID(str(obs_id))
            d_rows, o_rows = dets.get(oid, []), ocr.get(oid, [])
            frames.append(
                FrameEvidence(
                    frame_id=oid,
                    session_id=session_id,
                    captured_at=captured_at,
                    detections=[
                        ObjectDetection(label=r[1], confidence=float(r[2]),
                                        bbox=BoundingBox(x_min=r[3], y_min=r[4], x_max=r[5], y_max=r[6]))
                        for r in d_rows
                    ],
                    ocr_lines=[
                        OcrLine(text=r[1], language=r[2], confidence=float(r[3]),
                                bbox=BoundingBox(x_min=r[4], y_min=r[5], x_max=r[6], y_max=r[7]))
                        for r in o_rows
                    ],
                    storage_ref=None,
                    clip_embedding=json.loads(extra[2]) if len(extra) > 2 and extra[2] else None,
                    provenance=EvidenceProvenance(
                        pipeline_version=version,
                        processed_width=width,
                        processed_height=height,
                        detection=AnalysisRun(
                            provider=d_rows[0][7] if d_rows else "unknown",
                            model_version=d_rows[0][8] if d_rows else None,
                            status=det_status,
                        ),
                        ocr=AnalysisRun(
                            provider=o_rows[0][8] if o_rows else "unknown",
                            model_version=o_rows[0][9] if o_rows else None,
                            status="skipped" if ocr_skipped else ocr_status,
                            issue="cadence_5s" if ocr_skipped else None,
                        ),
                        embedding=AnalysisRun(provider=extra[3] or "unknown", model_version=extra[4], status="ok")
                        if len(extra) > 4 and extra[2] else None,
                    ),
                )
            )
        return frames

    def delete_session(self, session_id) -> int:
        with self._db.transaction():
            return len(self._db.execute(DELETE_SESSION + " RETURNING observation_id", (session_id,)))

    def purge_expired(self, now) -> int:
        with self._db.transaction():
            cutoff = self._cutoff(now)
            self._db.execute(
                "DELETE FROM session_store_frames f USING visual_observations o "
                "WHERE f.session_id = o.session_id AND f.frame_id = o.observation_id "
                "AND f.captured_at <= o.captured_at AND (o.purge_after <= %s OR o.captured_at <= %s)",
                (now, cutoff),
            )
            if self._retention is not None:
                self._db.execute("DELETE FROM session_store_frames WHERE captured_at <= %s", (cutoff,))
            return len(self._db.execute(PURGE_EXPIRED + " RETURNING observation_id", (now, cutoff)))

