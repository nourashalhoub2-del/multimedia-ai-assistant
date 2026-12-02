"""PostgreSQL-backed ``SessionRegistry`` (migration 0001)."""

from __future__ import annotations

import json
import logging
import secrets
import threading
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from app.core.datetime_utils import utc_now
from app.core.exceptions import ConflictError, ServiceUnavailableError, UnauthorizedError
from app.schemas.sessions import ConsentInput, ConsentRecord, CredentialRole, SessionCredential, SessionResponse
from app.services.memory.visual_memory import SqlConnection
from app.services.sessions.registry import (
    AuditAction,
    MediaSnapshot,
    Principal,
    PurgeResult,
    RetentionAuditEvent,
    derive_room_name,
    media_consent_withdrawn,
    purge_after,
    _hash_token,
    _TOKEN_PREFIX,
    _TOKEN_BYTES,
)

logger = logging.getLogger(__name__)

_INSERT_SESSION = (
    "INSERT INTO assistant_sessions "
    "(session_id, created_at, expires_at, ended_at, purge_after, viewer_grants_issued, room_generation) "
    "VALUES (%s, %s, %s, NULL, %s, 0, 0)"
)
_INSERT_CONSENT = (
    "INSERT INTO session_consent_records "
    "(consent_id, session_id, policy_version, camera, microphone, live_stream, media_persistence, recorded_at, image_storage) "
    "VALUES (%s, %s, %s, %s, %s, %s, false, %s, %s)"
)
_INSERT_CREDENTIAL = (
    "INSERT INTO session_credentials "
    "(credential_id, session_id, role, token_sha256, created_at, expires_at, revoked_at) "
    "VALUES (%s, %s, %s, %s, %s, %s, NULL)"
)
_INSERT_AUDIT = (
    "INSERT INTO retention_audit_events (event_id, session_id, action, occurred_at, details) "
    "VALUES (%s, %s, %s, %s, %s::jsonb)"
)
_AUTH_BY_TOKEN = (
    "SELECT c.credential_id, c.session_id, c.role, c.expires_at, c.revoked_at, "
    "s.expires_at AS session_expires, s.ended_at "
    "FROM session_credentials c "
    "JOIN assistant_sessions s ON s.session_id = c.session_id "
    "WHERE c.token_sha256 = %s"
)
_SESSION_ROW = (
    "SELECT session_id, created_at, expires_at, ended_at, viewer_grants_issued, room_generation "
    "FROM assistant_sessions WHERE session_id = %s"
)
_LATEST_CONSENT = (
    "SELECT policy_version, camera, microphone, live_stream, recorded_at, image_storage "
    "FROM session_consent_records WHERE session_id = %s "
    "ORDER BY recorded_at DESC LIMIT 1"
)
_COUNT_ACTIVE = (
    "SELECT COUNT(*) FROM assistant_sessions "
    "WHERE ended_at IS NULL AND expires_at > %s"
)
_COUNT_STORED = "SELECT COUNT(*) FROM assistant_sessions"
_UPDATE_ROOM_GEN = (
    "UPDATE assistant_sessions SET room_generation = %s WHERE session_id = %s"
)
_UPDATE_VIEWER_COUNT = (
    "UPDATE assistant_sessions SET viewer_grants_issued = viewer_grants_issued + 1 "
    "WHERE session_id = %s RETURNING viewer_grants_issued"
)
_SELECT_VIEWER_COUNT = (
    "SELECT viewer_grants_issued FROM assistant_sessions WHERE session_id = %s FOR UPDATE"
)
_END_SESSION = (
    "UPDATE assistant_sessions SET ended_at = %s, purge_after = %s "
    "WHERE session_id = %s AND ended_at IS NULL"
)
_REVOKE_CREDS = (
    "UPDATE session_credentials SET revoked_at = %s "
    "WHERE session_id = %s AND revoked_at IS NULL"
)
_AUDIT_LIST = (
    "SELECT event_id, session_id, action, occurred_at, details "
    "FROM retention_audit_events WHERE (%s::uuid IS NULL OR session_id = %s) "
    "ORDER BY occurred_at"
)
_HAS_EXPIRY_AUDIT = (
    "SELECT 1 FROM retention_audit_events "
    "WHERE session_id = %s AND action = 'session_expired' LIMIT 1"
)
_ALL_SESSIONS_PURGE = (
    "SELECT session_id, expires_at, ended_at, room_generation FROM assistant_sessions"
)
_DELETE_SESSION = "DELETE FROM assistant_sessions WHERE session_id = %s"


class PostgresSessionRegistry:
    """Durable session metadata in PostgreSQL (development/test until team approval)."""

    def __init__(
        self,
        db: SqlConnection,
        raw_connection: Any,
        *,
        session_ttl_seconds: int,
        viewer_grant_ttl_seconds: int,
        max_viewer_grants: int,
        metadata_retention_seconds: int,
        max_active_sessions: int | None = None,
        max_stored_sessions: int | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._db = db
        self._conn = raw_connection
        self._session_ttl = timedelta(seconds=session_ttl_seconds)
        self._viewer_ttl = timedelta(seconds=viewer_grant_ttl_seconds)
        self._max_viewer_grants = max_viewer_grants
        self._metadata_retention = timedelta(seconds=metadata_retention_seconds)
        self._max_active = max_active_sessions
        self._max_stored = max_stored_sessions
        self._clock = clock
        # The registry and its derived stores share SQL ownership, not just the
        # registry's methods. Same-thread nested scopes remain valid savepoints.
        self._lock = getattr(db, "ownership_lock", threading.Lock())

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:  # noqa: BLE001
            logger.debug("postgres session registry connection close failed", exc_info=True)

    def build_visual_memory(self, *, retention: timedelta | None = None):
        """Reuse this registry's SQL connection for session-scoped visual memory."""
        from app.services.memory.visual_memory import PostgresVisualMemory

        return PostgresVisualMemory(self._db, clock=self._clock, retention=retention)

    def build_session_store(self, *, max_frames_per_session: int, retention: timedelta | None = None):
        """Reuse this registry's SQL connection for durable frame/Q&A history."""
        from app.services.storage.postgres_session_store import PostgresSessionStore

        return PostgresSessionStore(self._db, max_frames_per_session=max_frames_per_session,
                                    clock=self._clock, retention=retention)

    def now(self) -> datetime:
        return self._clock()

    def _status(self, *, ended_at: datetime | None, expires_at: datetime, now: datetime) -> str:
        if ended_at is not None:
            return "ended"
        if now >= expires_at:
            return "expired"
        return "active"

    def _audit(self, session_id: UUID, action: AuditAction, now: datetime, details: dict | None = None) -> None:
        self._db.execute(
            _INSERT_AUDIT,
            (str(uuid4()), str(session_id), action, now, json.dumps(details or {})),
        )

    def _load_consent(self, session_id: UUID) -> ConsentRecord:
        rows = self._db.execute(_LATEST_CONSENT, (str(session_id),))
        if not rows:
            raise UnauthorizedError("Session credential is not valid.")
        policy_version, camera, microphone, live_stream, recorded_at, image_storage = rows[0]
        return ConsentRecord(
            policy_version=policy_version,
            camera=camera,
            microphone=microphone,
            live_stream=live_stream,
            media_persistence=False,
            image_storage=image_storage,
            recorded_at=recorded_at,
        )

    def _to_response(
        self,
        session_id: UUID,
        created_at: datetime,
        expires_at: datetime,
        ended_at: datetime | None,
        room_generation: int,
        consent: ConsentRecord,
        now: datetime,
    ) -> SessionResponse:
        status = self._status(ended_at=ended_at, expires_at=expires_at, now=now)
        return SessionResponse(
            session_id=session_id,
            status=status,  # type: ignore[arg-type]
            room_name=derive_room_name(session_id, room_generation),
            created_at=created_at,
            expires_at=expires_at,
            ended_at=ended_at,
            consent=consent,
        )

    def _require_active(self, ended_at: datetime | None, expires_at: datetime, now: datetime) -> None:
        status = self._status(ended_at=ended_at, expires_at=expires_at, now=now)
        if status == "ended":
            raise UnauthorizedError("Session has ended.", error="session_ended")
        if status == "expired":
            raise UnauthorizedError("Session has expired.", error="session_expired")

    def _issue_credential(
        self,
        session_id: UUID,
        role: CredentialRole,
        credential_expires: datetime,
        session_expires: datetime,
    ) -> SessionCredential:
        token = _TOKEN_PREFIX + secrets.token_urlsafe(_TOKEN_BYTES)
        digest = _hash_token(token)
        credential_id = uuid4()
        expires_at = min(credential_expires, session_expires)
        now = self._clock()
        self._db.execute(
            _INSERT_CREDENTIAL,
            (str(credential_id), str(session_id), role, digest, now, expires_at),
        )
        return SessionCredential(
            access_token=token,
            role=role,
            credential_id=credential_id,
            expires_at=expires_at,
        )

    def create_session(self, consent: ConsentInput) -> tuple[SessionResponse, SessionCredential]:
        now = self._clock()
        session_id = uuid4()
        expires_at = now + self._session_ttl
        purge_at = purge_after(expires_at, None, self._metadata_retention)
        with self._lock:
            with self._db.transaction():
                if self._max_stored is not None:
                    stored = int(self._db.execute(_COUNT_STORED)[0][0])
                    if stored >= self._max_stored:
                        raise ServiceUnavailableError(
                            "The server has reached its session storage limit. Try again later.",
                            error="session_capacity_reached",
                        )
                if self._max_active is not None:
                    active = int(self._db.execute(_COUNT_ACTIVE, (now,))[0][0])
                    if active >= self._max_active:
                        raise ServiceUnavailableError(
                            "The server has reached its active session limit. Try again later.",
                            error="session_capacity_reached",
                        )
                self._db.execute(
                    _INSERT_SESSION,
                    (str(session_id), now, expires_at, purge_at),
                )
                consent_id = uuid4()
                record = ConsentRecord(**consent.model_dump(), recorded_at=now)
                self._db.execute(
                    _INSERT_CONSENT,
                    (
                        str(consent_id),
                        str(session_id),
                        record.policy_version,
                        record.camera,
                        record.microphone,
                        record.live_stream,
                        now,
                        record.image_storage,
                    ),
                )
                credential = self._issue_credential(session_id, "owner", expires_at, expires_at)
                self._audit(session_id, "session_created", now)
        response = self._to_response(session_id, now, expires_at, None, 0, record, now)
        return response, credential

    def authenticate(self, token: str) -> Principal:
        if not token or not token.startswith(_TOKEN_PREFIX):
            raise UnauthorizedError("Session credential is not valid.")
        now = self._clock()
        with self._lock:
            rows = self._db.execute(_AUTH_BY_TOKEN, (_hash_token(token),))
            if not rows:
                raise UnauthorizedError("Session credential is not valid.")
            cred_id, session_id, role, cred_exp, revoked_at, sess_exp, ended_at = rows[0]
            if revoked_at is not None:
                raise UnauthorizedError("Session credential is not valid.")
            self._require_active(ended_at, sess_exp, now)
            if now >= cred_exp:
                raise UnauthorizedError("Session credential has expired.", error="credential_expired")
            return Principal(
                session_id=UUID(str(session_id)),
                role=role,
                credential_id=UUID(str(cred_id)),
                expires_at=cred_exp,
            )

    def get_session(self, session_id: UUID) -> SessionResponse:
        now = self._clock()
        with self._lock:
            rows = self._db.execute(_SESSION_ROW, (str(session_id),))
            if not rows:
                raise UnauthorizedError("Session credential is not valid.")
            sid, created_at, expires_at, ended_at, _, room_generation = rows[0]
            consent = self._load_consent(session_id)
            return self._to_response(
                UUID(str(sid)), created_at, expires_at, ended_at, int(room_generation), consent, now
            )

    def consent_for(self, session_id: UUID) -> ConsentRecord:
        with self._lock:
            return self._load_consent(session_id)

    def media_snapshot(self, session_id: UUID) -> MediaSnapshot:
        now = self._clock()
        with self._lock:
            rows = self._db.execute(_SESSION_ROW, (str(session_id),))
            if not rows:
                raise UnauthorizedError("Session credential is not valid.")
            _, _, expires_at, ended_at, _, room_generation = rows[0]
            self._require_active(ended_at, expires_at, now)
            consent = self._load_consent(session_id)
            return MediaSnapshot(
                consent=consent,
                room_name=derive_room_name(session_id, int(room_generation)),
                room_generation=int(room_generation),
            )

    def update_consent(self, session_id: UUID, consent: ConsentInput) -> SessionResponse:
        now = self._clock()
        with self._lock:
            with self._db.transaction():
                # Serialize grants/revocations with private-image reads/writes.
                rows = self._db.execute(_SESSION_ROW + " FOR NO KEY UPDATE", (str(session_id),))
                if not rows:
                    raise UnauthorizedError("Session credential is not valid.")
                sid, created_at, expires_at, ended_at, _, room_generation = rows[0]
                self._require_active(ended_at, expires_at, now)
                prior = self._load_consent(session_id)
                consent_time = max(now, prior.recorded_at + timedelta(microseconds=1))
                new_record = ConsentRecord(**consent.model_dump(), recorded_at=consent_time)
                details: dict[str, int | str] = {}
                if media_consent_withdrawn(prior, new_record):
                    room_generation = int(room_generation) + 1
                    self._db.execute(_UPDATE_ROOM_GEN, (room_generation, str(session_id)))
                    details["room_generation"] = room_generation
                consent_id = uuid4()
                self._db.execute(
                    _INSERT_CONSENT,
                    (
                        str(consent_id),
                        str(session_id),
                        new_record.policy_version,
                        new_record.camera,
                        new_record.microphone,
                        new_record.live_stream,
                        consent_time,
                        new_record.image_storage,
                    ),
                )
                if not new_record.image_storage or not new_record.camera:
                    self._db.execute(
                        "UPDATE visual_observations SET anonymized_jpeg = NULL WHERE session_id = %s "
                        "AND anonymized_jpeg IS NOT NULL", (str(session_id),))
                self._audit(session_id, "consent_updated", now, details or None)
            return self._to_response(
                UUID(str(sid)), created_at, expires_at, ended_at, int(room_generation), new_record, now
            )

    def issue_viewer_credential(self, session_id: UUID) -> SessionCredential:
        now = self._clock()
        with self._lock:
            with self._db.transaction():
                rows = self._db.execute(_SELECT_VIEWER_COUNT, (str(session_id),))
                if not rows:
                    raise UnauthorizedError("Session credential is not valid.")
                (viewer_grants,) = rows[0]
                session_rows = self._db.execute(_SESSION_ROW, (str(session_id),))
                _, _, expires_at, ended_at, _, _ = session_rows[0]
                self._require_active(ended_at, expires_at, now)
                if int(viewer_grants) >= self._max_viewer_grants:
                    raise ConflictError(
                        "Viewer grant limit reached for this session.",
                        error="viewer_grant_limit",
                    )
                self._db.execute(_UPDATE_VIEWER_COUNT, (str(session_id),))
                return self._issue_credential(
                    session_id, "viewer", now + self._viewer_ttl, expires_at
                )

    def end_session(self, session_id: UUID) -> SessionResponse:
        now = self._clock()
        with self._lock:
            with self._db.transaction():
                rows = self._db.execute(_SESSION_ROW, (str(session_id),))
                if not rows:
                    raise UnauthorizedError("Session credential is not valid.")
                sid, created_at, expires_at, ended_at, _, room_generation = rows[0]
                consent = self._load_consent(session_id)
                if ended_at is None:
                    new_purge = purge_after(expires_at, now, self._metadata_retention)
                    self._db.execute(_END_SESSION, (now, new_purge, str(session_id)))
                    self._db.execute(
                        "UPDATE visual_observations SET anonymized_jpeg = NULL WHERE session_id = %s "
                        "AND anonymized_jpeg IS NOT NULL", (str(session_id),))
                    self._db.execute(_REVOKE_CREDS, (now, str(session_id)))
                    revoked = self._db.execute(
                        "SELECT COUNT(*) FROM session_credentials WHERE session_id = %s",
                        (str(session_id),),
                    )[0][0]
                    self._audit(
                        session_id,
                        "session_ended",
                        now,
                        {"revoked_credentials": int(revoked)},
                    )
                    ended_at = now
            return self._to_response(
                UUID(str(sid)), created_at, expires_at, ended_at, int(room_generation), consent, now
            )

    def purge_expired(self, *, retention_seconds: int, batch_limit: int = 100) -> PurgeResult:
        if retention_seconds < 0:
            raise ValueError("retention_seconds must be >= 0")
        if batch_limit < 1:
            raise ValueError("batch_limit must be >= 1")
        retention = timedelta(seconds=retention_seconds)
        now = self._clock()
        newly_expired = 0
        expired_rooms: list[str] = []
        with self._lock:
            with self._db.transaction():
                active_rows = self._db.execute(
                    "SELECT session_id, expires_at, ended_at, room_generation FROM assistant_sessions "
                    "WHERE ended_at IS NULL AND expires_at <= %s",
                    (now,),
                )
                for sid, expires_at, ended_at, room_gen in active_rows:
                    del ended_at
                    if not self._db.execute(_HAS_EXPIRY_AUDIT, (str(sid),)):
                        newly_expired += 1
                        expired_rooms.append(derive_room_name(UUID(str(sid)), int(room_gen)))
                        self._audit(UUID(str(sid)), "session_expired", now)
                candidates = self._db.execute(_ALL_SESSIONS_PURGE)
                eligible: list[tuple[UUID, int, datetime]] = []
                for sid, expires_at, ended_at, room_gen in candidates:
                    due_at = purge_after(expires_at, ended_at, retention)
                    if due_at <= now:
                        eligible.append((UUID(str(sid)), int(room_gen), due_at))
                eligible.sort(key=lambda row: row[2])
                due = eligible[:batch_limit]
                remaining = max(0, len(eligible) - len(due))
                purged_credentials = 0
                purged_ids: list[UUID] = []
                for sid, _room_gen, _due_at in due:
                    creds = self._db.execute(
                        "SELECT COUNT(*) FROM session_credentials WHERE session_id = %s",
                        (str(sid),),
                    )[0][0]
                    purged_credentials += int(creds)
                    purged_ids.append(sid)
                    self._db.execute(_DELETE_SESSION, (str(sid),))
                    self._audit(
                        sid,
                        "session_purged",
                        now,
                        {"credentials_deleted": int(creds), "retention_seconds": retention_seconds},
                    )
        return PurgeResult(
            purged_sessions=len(due),
            purged_credentials=purged_credentials,
            newly_expired=newly_expired,
            remaining_due=remaining,
            expired_rooms=tuple(expired_rooms),
            purged_session_ids=tuple(purged_ids),
        )

    def audit_events(self, session_id: UUID | None = None) -> list[RetentionAuditEvent]:
        with self._lock:
            sid = None if session_id is None else str(session_id)
            rows = self._db.execute(_AUDIT_LIST, (sid, sid))
            out: list[RetentionAuditEvent] = []
            for event_id, sid_row, action, occurred_at, details in rows:
                detail_obj = details if isinstance(details, dict) else json.loads(details or "{}")
                out.append(
                    RetentionAuditEvent(
                        event_id=UUID(str(event_id)),
                        session_id=UUID(str(sid_row)),
                        action=action,  # type: ignore[arg-type]
                        occurred_at=occurred_at,
                        details=detail_obj,
                    )
                )
            return out
