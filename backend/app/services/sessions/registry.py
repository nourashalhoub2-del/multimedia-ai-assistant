"""Session lifecycle, consent, bearer-credential and retention registry.

``SessionRegistry`` is the storage-independent contract. ``InMemorySessionRegistry``
is the only implementation today; a PostgreSQL implementation is planned
(docs/session-persistence-retention-plan.md) and must pass the same behaviour
suite (tests/test_session_registry_contract.py).

Stored: session metadata, consent flags, SHA-256 hashes of credentials and
content-free retention audit events. Never stored: media, frames, question text,
OCR text or plaintext credentials.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from app.core.datetime_utils import utc_now
from app.core.exceptions import (
    ConflictError,
    ServiceUnavailableError,
    UnauthorizedError,
)
from app.schemas.sessions import (
    ConsentInput,
    ConsentRecord,
    CredentialRole,
    SessionCredential,
    SessionResponse,
    SessionStatus,
)

Clock = Callable[[], datetime]

_TOKEN_BYTES = 32
_TOKEN_PREFIX = "vs_"


MEDIA_CONSENT_FIELDS = ("camera", "microphone", "live_stream")


def derive_room_name(session_id: UUID, generation: int = 0) -> str:
    """Server-controlled LiveKit room for a session's consent generation.

    Generation 0 keeps the original name ``assist-{session_id}``. Every media-consent
    withdrawal moves the session to a new generation (``assist-{session_id}-g{n}``),
    so LiveKit tokens issued before the withdrawal (whose room grant names the old
    room) can never join the room used after consent is re-granted. Never
    caller-selected (docs/livekit-room-generation-design.md).
    """
    if generation < 0:
        raise ValueError("generation must be >= 0")
    return f"assist-{session_id}" if generation == 0 else f"assist-{session_id}-g{generation}"


def media_consent_withdrawn(before: ConsentRecord, after: ConsentRecord) -> bool:
    """True if any media consent flag went from granted to not granted."""
    return (any(getattr(before, f) and not getattr(after, f) for f in MEDIA_CONSENT_FIELDS)
            or (before.policy_version == "backend-live-anonymization-v1"
                and after.policy_version != before.policy_version))


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Principal:
    """Authenticated caller, bound to exactly one session and one role."""

    session_id: UUID
    role: CredentialRole
    credential_id: UUID
    expires_at: datetime


AuditAction = Literal[
    "session_created",
    "consent_updated",
    "session_ended",
    "session_expired",
    "session_purged",
]


@dataclass(frozen=True)
class MediaSnapshot:
    """Consent and current room generation read under ONE lock acquisition.

    The token route must never combine consent from one moment with a room name
    from another: a concurrent withdrawal in between would yield a token whose
    grants and room disagree, or make the backend re-create a retired room.
    """

    consent: ConsentRecord
    room_name: str
    room_generation: int


@dataclass(frozen=True)
class RetentionAuditEvent:
    """Content-free lifecycle/deletion evidence (mirrors retention_audit_events).

    ``details`` may only hold counts and enumerated values: never media, question
    text, OCR text, tokens, hashes or other personal content.
    """

    event_id: UUID
    session_id: UUID
    action: AuditAction
    occurred_at: datetime
    details: dict[str, int | str] = field(default_factory=dict)


@dataclass(frozen=True)
class PurgeResult:
    purged_sessions: int
    purged_credentials: int
    newly_expired: int
    remaining_due: int
    # Current-generation LiveKit rooms of sessions that expired in this call, so
    # the caller can disconnect participants (expiry, unlike /end, has no request).
    expired_rooms: tuple[str, ...] = ()
    # IDs whose metadata was deleted in this call (for derived-evidence purge hooks).
    purged_session_ids: tuple[UUID, ...] = ()


def purge_after(expires_at: datetime, ended_at: datetime | None, retention: timedelta) -> datetime:
    """When session metadata becomes eligible for purge (plan §4; R1 pending)."""
    anchor = expires_at if ended_at is None else max(expires_at, ended_at)
    return anchor + retention


@dataclass
class _Credential:
    credential_id: UUID
    session_id: UUID
    role: CredentialRole
    expires_at: datetime
    revoked: bool = False


@dataclass
class _Session:
    session_id: UUID
    created_at: datetime
    expires_at: datetime
    consent: ConsentRecord
    ended_at: datetime | None = None
    credential_hashes: set[str] = field(default_factory=set)
    viewer_grants_issued: int = 0
    expiry_recorded: bool = False
    room_generation: int = 0


class SessionRegistry(Protocol):
    def create_session(
        self, consent: ConsentInput
    ) -> tuple[SessionResponse, SessionCredential]: ...

    def authenticate(self, token: str) -> Principal: ...

    def get_session(self, session_id: UUID) -> SessionResponse: ...

    def update_consent(
        self, session_id: UUID, consent: ConsentInput
    ) -> SessionResponse: ...

    def issue_viewer_credential(self, session_id: UUID) -> SessionCredential: ...

    def end_session(self, session_id: UUID) -> SessionResponse: ...

    def consent_for(self, session_id: UUID) -> ConsentRecord: ...

    def media_snapshot(self, session_id: UUID) -> MediaSnapshot:
        """Atomic (consent, current room) of an ACTIVE session; 401 if ended/expired."""
        ...

    def now(self) -> datetime: ...

    def purge_expired(
        self, *, retention_seconds: int, batch_limit: int = 100
    ) -> PurgeResult:
        """Delete session metadata whose purge_after has passed; record audit evidence.

        The retention period is supplied by the caller because it is pending
        approval (R1). Nothing schedules this automatically yet.
        """
        ...

    def audit_events(self, session_id: UUID | None = None) -> list[RetentionAuditEvent]: ...


class InMemorySessionRegistry:
    def __init__(
        self,
        *,
        session_ttl_seconds: int,
        viewer_grant_ttl_seconds: int,
        max_viewer_grants: int,
        max_active_sessions: int | None = None,
        max_stored_sessions: int | None = None,
        max_audit_events: int = 10_000,
        clock: Clock = utc_now,
    ) -> None:
        if max_active_sessions is not None and max_active_sessions < 1:
            raise ValueError("max_active_sessions must be >= 1")
        if max_stored_sessions is not None:
            if max_stored_sessions < 1:
                raise ValueError("max_stored_sessions must be >= 1")
            if max_active_sessions is not None and max_stored_sessions < max_active_sessions:
                raise ValueError("max_stored_sessions must be >= max_active_sessions")
        self._max_stored = max_stored_sessions
        if max_audit_events < 1:
            raise ValueError("max_audit_events must be >= 1")
        self._max_active = max_active_sessions
        self._session_ttl = timedelta(seconds=session_ttl_seconds)
        self._viewer_ttl = timedelta(seconds=viewer_grant_ttl_seconds)
        self._max_viewer_grants = max_viewer_grants
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: dict[UUID, _Session] = {}
        self._credentials: dict[str, _Credential] = {}
        # Bounded: oldest events are dropped (and counted) once full. Durable audit
        # retention is a pending decision (R2); this is in-memory evidence only.
        self._audit: deque[RetentionAuditEvent] = deque(maxlen=max_audit_events)
        self._audit_dropped = 0

    # ----- internal helpers (call with lock held) -----

    def _record(
        self,
        session_id: UUID,
        action: AuditAction,
        now: datetime,
        details: dict[str, int | str] | None = None,
    ) -> None:
        if len(self._audit) == self._audit.maxlen:
            self._audit_dropped += 1
        self._audit.append(
            RetentionAuditEvent(
                event_id=uuid4(),
                session_id=session_id,
                action=action,
                occurred_at=now,
                details=dict(details or {}),
            )
        )

    def _status(self, session: _Session, now: datetime) -> SessionStatus:
        if session.ended_at is not None:
            return "ended"
        if now >= session.expires_at:
            return "expired"
        return "active"

    def _to_response(self, session: _Session, now: datetime) -> SessionResponse:
        return SessionResponse(
            session_id=session.session_id,
            status=self._status(session, now),
            room_name=derive_room_name(session.session_id, session.room_generation),
            created_at=session.created_at,
            expires_at=session.expires_at,
            ended_at=session.ended_at,
            consent=session.consent,
        )

    def _require_session(self, session_id: UUID) -> _Session:
        session = self._sessions.get(session_id)
        if session is None:
            # Callers are authorized for session_id before reaching here, so this
            # only happens on internal misuse. Treat as an invalid credential.
            raise UnauthorizedError("Session credential is not valid.")
        return session

    def _require_active(self, session: _Session, now: datetime) -> None:
        status = self._status(session, now)
        if status == "ended":
            raise UnauthorizedError("Session has ended.", error="session_ended")
        if status == "expired":
            raise UnauthorizedError("Session has expired.", error="session_expired")

    def _issue(
        self, session: _Session, role: CredentialRole, expires_at: datetime
    ) -> SessionCredential:
        token = _TOKEN_PREFIX + secrets.token_urlsafe(_TOKEN_BYTES)
        digest = _hash_token(token)
        credential = _Credential(
            credential_id=uuid4(),
            session_id=session.session_id,
            role=role,
            expires_at=min(expires_at, session.expires_at),
        )
        self._credentials[digest] = credential
        session.credential_hashes.add(digest)
        return SessionCredential(
            access_token=token,
            role=role,
            credential_id=credential.credential_id,
            expires_at=credential.expires_at,
        )

    def _evict_inactive_for_capacity(self, now: datetime) -> None:
        """Hard memory bound: purge ended/expired sessions early, oldest first.

        Only inactive sessions are evicted; their credentials are already unusable,
        so the only loss is the informative session_expired/session_ended error
        during the retention grace window. Active sessions are never evicted.
        """
        if self._max_stored is None or len(self._sessions) < self._max_stored:
            return
        inactive = sorted(
            (s for s in self._sessions.values() if self._status(s, now) != "active"),
            key=lambda s: s.expires_at if s.ended_at is None else max(s.expires_at, s.ended_at),
        )
        for session in inactive:
            if len(self._sessions) < self._max_stored:
                break
            for digest in session.credential_hashes:
                self._credentials.pop(digest, None)
            del self._sessions[session.session_id]
            self._record(
                session.session_id,
                "session_purged",
                now,
                {"credentials_deleted": len(session.credential_hashes), "capacity_eviction": 1},
            )

    def _active_count(self, now: datetime) -> int:
        return sum(1 for s in self._sessions.values() if self._status(s, now) == "active")

    # ----- public API -----

    def active_session_count(self) -> int:
        now = self._clock()
        with self._lock:
            return self._active_count(now)

    def stored_session_count(self) -> int:
        """Active + ended/expired sessions not yet purged (memory footprint)."""
        with self._lock:
            return len(self._sessions)

    @property
    def audit_events_dropped(self) -> int:
        with self._lock:
            return self._audit_dropped

    def now(self) -> datetime:
        """The clock used for all expiry decisions (shared with token TTL capping)."""
        return self._clock()

    def create_session(
        self, consent: ConsentInput
    ) -> tuple[SessionResponse, SessionCredential]:
        now = self._clock()
        session = _Session(
            session_id=uuid4(),
            created_at=now,
            expires_at=now + self._session_ttl,
            consent=ConsentRecord(**consent.model_dump(), recorded_at=now),
        )
        with self._lock:
            self._evict_inactive_for_capacity(now)
            if self._max_stored is not None and len(self._sessions) >= self._max_stored:
                raise ServiceUnavailableError(
                    "The server has reached its session storage limit. Try again later.",
                    error="session_capacity_reached",
                )
            if self._max_active is not None and self._active_count(now) >= self._max_active:
                raise ServiceUnavailableError(
                    "The server has reached its active session limit. Try again later.",
                    error="session_capacity_reached",
                )
            self._sessions[session.session_id] = session
            credential = self._issue(session, "owner", session.expires_at)
            self._record(session.session_id, "session_created", now)
            return self._to_response(session, now), credential

    def authenticate(self, token: str) -> Principal:
        if not token or not token.startswith(_TOKEN_PREFIX):
            raise UnauthorizedError("Session credential is not valid.")
        now = self._clock()
        with self._lock:
            credential = self._credentials.get(_hash_token(token))
            if credential is None or credential.revoked:
                raise UnauthorizedError("Session credential is not valid.")
            session = self._require_session(credential.session_id)
            self._require_active(session, now)
            if now >= credential.expires_at:
                raise UnauthorizedError(
                    "Session credential has expired.", error="credential_expired"
                )
            return Principal(
                session_id=credential.session_id,
                role=credential.role,
                credential_id=credential.credential_id,
                expires_at=credential.expires_at,
            )

    def get_session(self, session_id: UUID) -> SessionResponse:
        now = self._clock()
        with self._lock:
            return self._to_response(self._require_session(session_id), now)

    def consent_for(self, session_id: UUID) -> ConsentRecord:
        with self._lock:
            return self._require_session(session_id).consent

    def media_snapshot(self, session_id: UUID) -> MediaSnapshot:
        now = self._clock()
        with self._lock:
            session = self._require_session(session_id)
            self._require_active(session, now)
            return MediaSnapshot(
                consent=session.consent,
                room_name=derive_room_name(session.session_id, session.room_generation),
                room_generation=session.room_generation,
            )

    def update_consent(
        self, session_id: UUID, consent: ConsentInput
    ) -> SessionResponse:
        now = self._clock()
        with self._lock:
            session = self._require_session(session_id)
            self._require_active(session, now)
            new_consent = ConsentRecord(**consent.model_dump(), recorded_at=now)
            details: dict[str, int | str] = {}
            if media_consent_withdrawn(session.consent, new_consent):
                # Retire the current room: tokens already issued for it stay bound to it.
                session.room_generation += 1
                details["room_generation"] = session.room_generation
            session.consent = new_consent
            self._record(session_id, "consent_updated", now, details)
            return self._to_response(session, now)

    def issue_viewer_credential(self, session_id: UUID) -> SessionCredential:
        now = self._clock()
        with self._lock:
            session = self._require_session(session_id)
            self._require_active(session, now)
            if session.viewer_grants_issued >= self._max_viewer_grants:
                raise ConflictError(
                    "Viewer grant limit reached for this session.",
                    error="viewer_grant_limit",
                )
            session.viewer_grants_issued += 1
            return self._issue(session, "viewer", now + self._viewer_ttl)

    def end_session(self, session_id: UUID) -> SessionResponse:
        now = self._clock()
        with self._lock:
            session = self._require_session(session_id)
            if session.ended_at is None:
                session.ended_at = now
                self._record(
                    session_id,
                    "session_ended",
                    now,
                    {"revoked_credentials": len(session.credential_hashes)},
                )
            for digest in session.credential_hashes:
                cred = self._credentials.get(digest)
                if cred is not None:
                    self._credentials[digest] = replace(cred, revoked=True)
            return self._to_response(session, now)

    def purge_expired(
        self, *, retention_seconds: int, batch_limit: int = 100
    ) -> PurgeResult:
        if retention_seconds < 0:
            raise ValueError("retention_seconds must be >= 0")
        if batch_limit < 1:
            raise ValueError("batch_limit must be >= 1")
        retention = timedelta(seconds=retention_seconds)
        now = self._clock()
        with self._lock:
            newly_expired = 0
            expired_rooms: list[str] = []
            for session in self._sessions.values():
                if (
                    session.ended_at is None
                    and not session.expiry_recorded
                    and now >= session.expires_at
                ):
                    session.expiry_recorded = True
                    newly_expired += 1
                    expired_rooms.append(
                        derive_room_name(session.session_id, session.room_generation)
                    )
                    self._record(session.session_id, "session_expired", now)

            due = sorted(
                (
                    s
                    for s in self._sessions.values()
                    if purge_after(s.expires_at, s.ended_at, retention) <= now
                ),
                key=lambda s: purge_after(s.expires_at, s.ended_at, retention),
            )
            batch, remaining = due[:batch_limit], due[batch_limit:]
            purged_credentials = 0
            purged_ids: list[UUID] = []
            for session in batch:
                for digest in session.credential_hashes:
                    if self._credentials.pop(digest, None) is not None:
                        purged_credentials += 1
                purged_ids.append(session.session_id)
                del self._sessions[session.session_id]
                self._record(
                    session.session_id,
                    "session_purged",
                    now,
                    {
                        "credentials_deleted": len(session.credential_hashes),
                        "retention_seconds": retention_seconds,
                    },
                )
            return PurgeResult(
                purged_sessions=len(batch),
                purged_credentials=purged_credentials,
                newly_expired=newly_expired,
                remaining_due=len(remaining),
                expired_rooms=tuple(expired_rooms),
                purged_session_ids=tuple(purged_ids),
            )

    def audit_events(self, session_id: UUID | None = None) -> list[RetentionAuditEvent]:
        with self._lock:
            return [
                e for e in self._audit if session_id is None or e.session_id == session_id
            ]
