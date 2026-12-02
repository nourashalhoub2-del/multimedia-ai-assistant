"""Task 27/28 — deterministic LiveKit room ↔ session binding (no server)."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.core.exceptions import ForbiddenError
from app.services.livekit.session_binding import (
    assert_room_matches_session,
    expected_publisher_identity,
    parse_assist_room,
    verify_publisher_identity,
)
from app.services.sessions.registry import derive_room_name

SID = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")


def test_parse_assist_room_with_generation() -> None:
    room = derive_room_name(SID, 2)
    parsed = parse_assist_room(room)
    assert parsed.session_id == SID
    assert parsed.generation == 2


def test_stale_room_generation_rejected() -> None:
    current = derive_room_name(SID, 3)
    with pytest.raises(ForbiddenError):
        assert_room_matches_session(SID, 2, current)


def test_publisher_identity_must_match_session() -> None:
    verify_publisher_identity(SID, expected_publisher_identity(SID))
    with pytest.raises(ForbiddenError):
        verify_publisher_identity(SID, "mobile-other")
