"""LiveKit token endpoint (docs/api-contract.md §4.1, docs/session-auth-contract.md)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.auth import LegacyPrincipalDep, authorize_session
from app.api.deps import (
    get_livekit_rtc_coordinator_optional,
    get_room_controller,
    get_session_registry,
    get_token_rate_limiter,
)
from app.services.livekit.token import derive_participant_identity
from app.config import Settings, get_settings
from app.schemas.errors import ErrorResponse
from app.schemas.livekit import LiveKitTokenCreate, LiveKitTokenResponse
from app.core.exceptions import ServiceUnavailableError, TooManyRequestsError, UnauthorizedError
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.livekit.room_control import (
    RoomController,
    RoomControlError,
    close_room_safely,
)
from app.services.livekit.token import create_session_livekit_token
from app.services.sessions.registry import SessionRegistry

router = APIRouter(tags=["livekit"])


@router.post(
    "/livekit/token",
    response_model=LiveKitTokenResponse,
    responses={
        401: {"model": ErrorResponse, "description": "Missing or invalid session credential"},
        403: {"model": ErrorResponse, "description": "Wrong session, role, identity, room or missing consent"},
        429: {"model": ErrorResponse, "description": "Per-session token rate limit (livekit_token_rate_limited)"},
        503: {"model": ErrorResponse, "description": "Streaming disabled (streaming_disabled) or LiveKit not configured"},
    },
    summary="Issue a session-bound LiveKit room access token",
)
def post_livekit_token(
    body: LiveKitTokenCreate,
    principal: LegacyPrincipalDep,
    registry: Annotated[SessionRegistry, Depends(get_session_registry)],
    settings: Annotated[Settings, Depends(get_settings)],
    rooms: Annotated[RoomController, Depends(get_room_controller)],
    limiter: Annotated[SlidingWindowRateLimiter | None, Depends(get_token_rate_limiter)] = None,
) -> LiveKitTokenResponse:
    if principal is None:
        # Legacy mode never covers real media: a session credential is always required.
        raise UnauthorizedError(
            "A session credential is required to obtain a LiveKit token."
        )
    authorize_session(principal, body.session_id, ("owner", "viewer"))
    if limiter is not None:
        decision = limiter.check(str(principal.session_id))
        if not decision.allowed:
            raise TooManyRequestsError(
                "Too many LiveKit token requests for this session.",
                retry_after_seconds=decision.retry_after_seconds,
                error="livekit_token_rate_limited",
            )
    # Consent and room generation from ONE atomic read (never two separate reads:
    # a withdrawal in between would mix new-room with old-consent grants).
    snapshot = registry.media_snapshot(principal.session_id)
    token = create_session_livekit_token(
        body,
        principal,
        snapshot.consent,
        settings,
        now=registry.now(),
        room_name=snapshot.room_name,
    )
    # Only reached after every auth, consent and MEDIA_STREAMING_ENABLED gate passed.
    # With a real room controller, the room is created server-side here, so a LiveKit
    # server running with room.auto_create: false cannot be rejoined after a close.
    try:
        if settings.backend_live_anonymization_enabled:
            from app.services.livekit.privacy_rooms import rooms as privacy_rooms
            for name in privacy_rooms(snapshot.room_name):
                rooms.ensure_room(name)
        else:
            rooms.ensure_room(token.room_name)
    except RoomControlError as exc:
        raise ServiceUnavailableError(
            "The live session room is not available. Try again later."
        ) from exc
    _require_room_still_current(registry, rooms, principal.session_id, snapshot.room_name)
    if body.role == "publisher":
        coordinator = get_livekit_rtc_coordinator_optional()
        if settings.backend_live_anonymization_enabled and coordinator is None:
            raise ServiceUnavailableError("Privacy worker unavailable.")
        if coordinator is not None:
            coordinator.schedule_publisher(  # type: ignore[union-attr]
                room_name=snapshot.room_name,
                publisher_identity=derive_participant_identity(principal),
            )
    return token


def _require_room_still_current(
    registry: SessionRegistry, rooms: RoomController, session_id: UUID, room_name: str
) -> None:
    """Re-check after ensure_room: fail closed if the room was retired meanwhile.

    A withdrawal or session end that committed between the snapshot and the room
    creation may already have issued its DeleteRoom, which our CreateRoom then
    undid. Close the room again and withhold the token; the client retries and
    gets a token for the current generation (or a 401/403).
    Same-generation consent changes can only ADD grants (any withdrawal moves
    the generation), so the token's grants are never broader than consent.
    """
    try:
        current = registry.media_snapshot(session_id)
    except UnauthorizedError:
        close_room_safely(rooms, room_name, reason="session_ended")
        raise
    if current.room_name != room_name:
        close_room_safely(rooms, room_name, reason="consent_withdrawn")
        raise ServiceUnavailableError(
            "Consent changed while the token was being issued. Request a new token."
        )
