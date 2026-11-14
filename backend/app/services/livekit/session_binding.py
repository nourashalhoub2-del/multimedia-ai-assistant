"""Map LiveKit room names to sessions (server-derived names only)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from app.core.exceptions import ForbiddenError
from app.services.sessions.registry import SessionRegistry, derive_room_name

_ROOM = re.compile(
    r"^assist-(?P<sid>[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})(?:-g(?P<gen>\d+))?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ParsedRoom:
    session_id: UUID
    generation: int


def parse_assist_room(room_name: str) -> ParsedRoom:
    match = _ROOM.match(room_name.strip())
    if not match:
        raise ForbiddenError("LiveKit room is not a recognized assist room.", error="forbidden")
    sid = UUID(match.group("sid"))
    gen = int(match.group("gen") or "0")
    return ParsedRoom(sid, gen)


def expected_publisher_identity(session_id: UUID) -> str:
    return f"mobile-{session_id}"


def assert_room_matches_session(session_id: UUID, room_generation: int, room_name: str) -> None:
    expected = derive_room_name(session_id, room_generation)
    if room_name != expected:
        raise ForbiddenError(
            "LiveKit room does not match the active session room.",
            error="forbidden",
        )


def verify_publisher_identity(session_id: UUID, participant_identity: str) -> None:
    expected = expected_publisher_identity(session_id)
    if participant_identity != expected:
        raise ForbiddenError(
            "Video publisher identity does not match this session.",
            error="forbidden",
        )


def resolve_session_room(registry: SessionRegistry, room_name: str) -> ParsedRoom:
    """Resolve room → session and confirm it is the session's current assist room."""
    parsed = parse_assist_room(room_name)
    snapshot = registry.media_snapshot(parsed.session_id)
    assert_room_matches_session(parsed.session_id, snapshot.room_generation, room_name)
    if not snapshot.consent.camera or not snapshot.consent.live_stream:
        raise ForbiddenError(
            "Camera and live stream consent are required to sample frames.",
            error="consent_required",
        )
    return parsed
