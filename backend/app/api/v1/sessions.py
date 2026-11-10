"""Session lifecycle and consent endpoints (docs/session-auth-contract.md)."""

from __future__ import annotations

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status

from app.api.auth import PrincipalDep, authorize_session
from app.api.deps import (
    get_frame_ingestion_optional,
    get_memory_store,
    get_visual_memory_optional,
    get_room_controller,
    get_session_rate_limiter,
    get_session_registry,
)
from app.core.exceptions import TooManyRequestsError
from app.schemas.errors import ErrorResponse
from app.schemas.sessions import (
    ConsentInput,
    SessionCreate,
    SessionCreateResponse,
    SessionResponse,
    ViewerGrantResponse,
)
from app.config import Settings, get_settings
from app.services.livekit.room_control import RoomController, close_room_safely
from app.services.memory.visual_memory import VisualMemory
from app.services.storage.memory_store import SessionStore
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import SessionRegistry

logger = logging.getLogger(__name__)
router = APIRouter(tags=["sessions"])

Registry = Annotated[SessionRegistry, Depends(get_session_registry)]
Rooms = Annotated[RoomController, Depends(get_room_controller)]
Store = Annotated[SessionStore, Depends(get_memory_store)]
Memory = Annotated[VisualMemory | None, Depends(get_visual_memory_optional)]
Ingestion = Annotated[object | None, Depends(get_frame_ingestion_optional)]


def purge_derived_evidence(session_id: UUID, store: SessionStore, memory, ingestion) -> None:
    """Delete derived visual evidence of one session (never Q&A history, D9).

    Idempotent. Failures are isolated per store so one failing store never
    leaves the others undeleted; counts only are logged.
    """
    for action in (
        lambda: ingestion.forget_session(session_id) if ingestion is not None else 0,
        lambda: store.delete_frames(session_id),
        lambda: memory.delete_session(session_id) if memory is not None else 0,
    ):
        try:
            action()
        except Exception as exc:  # noqa: BLE001
            logger.error("evidence purge step failed (%s)", type(exc).__name__)

_AUTH_ERRORS: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse, "description": "Missing, invalid, expired or revoked credential"},
    403: {"model": ErrorResponse, "description": "Credential not permitted for this session or role"},
}


def enforce_session_create_rate_limit(
    request: Request,
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_session_rate_limiter)],
) -> None:
    """Per-client-address limit on unauthenticated session creation.

    Keyed by the ASGI client address. The app does not read proxy headers, but
    the ASGI server may rewrite the address from X-Forwarded-For for trusted
    peers: run uvicorn with --no-proxy-headers unless behind a trusted proxy
    (contract §2.7, D14). The global active-session cap bounds abuse regardless.
    """
    client_key = request.client.host if request.client else "unknown"
    decision = limiter.check(client_key)
    if not decision.allowed:
        raise TooManyRequestsError(
            "Too many session creation attempts. Try again later.",
            retry_after_seconds=decision.retry_after_seconds,
        )


@router.post(
    "/sessions",
    response_model=SessionCreateResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        429: {"model": ErrorResponse, "description": "Session creation rate limit exceeded (Retry-After header)"},
        503: {"model": ErrorResponse, "description": "Active session capacity reached (session_capacity_reached)"},
    },
    dependencies=[Depends(enforce_session_create_rate_limit)],
    summary="Start an assistant session and record explicit consent",
)
def create_session(body: SessionCreate, registry: Registry) -> SessionCreateResponse:
    session, credential = registry.create_session(body.consent)
    return SessionCreateResponse(session=session, credential=credential)


@router.get(
    "/sessions/{session_id}",
    response_model=SessionResponse,
    responses=_AUTH_ERRORS,
    summary="Get session status and consent state",
)
def get_session(
    session_id: UUID, principal: PrincipalDep, registry: Registry
) -> SessionResponse:
    authorize_session(principal, session_id, ("owner", "viewer"))
    return registry.get_session(session_id)


@router.put(
    "/sessions/{session_id}/consent",
    response_model=SessionResponse,
    responses=_AUTH_ERRORS,
    summary="Replace the session consent state (grant or withdraw)",
)
def put_consent(
    session_id: UUID,
    body: ConsentInput,
    principal: PrincipalDep,
    registry: Registry,
    rooms: Rooms,
    store: Store,
    settings: Annotated[Settings, Depends(get_settings)],
    memory: Memory = None,
    ingestion: Ingestion = None,
) -> SessionResponse:
    authorize_session(principal, session_id, ("owner",))
    previous = registry.get_session(session_id)
    previous_room = previous.room_name
    updated = registry.update_consent(session_id, body)
    if (
        settings.purge_evidence_on_camera_withdrawal
        and previous.consent.camera
        and not updated.consent.camera
    ):
        purge_derived_evidence(session_id, store, memory, ingestion)
    if updated.room_name != previous_room:
        # A media-consent withdrawal retired the previous room generation: close it.
        # Tokens issued for it stay bound to it and can never join the new room.
        close_room_safely(rooms, previous_room, reason="consent_withdrawn")
    return updated


@router.post(
    "/sessions/{session_id}/viewer-grants",
    response_model=ViewerGrantResponse,
    status_code=status.HTTP_201_CREATED,
    responses={**_AUTH_ERRORS, 409: {"model": ErrorResponse, "description": "Viewer grant limit reached"}},
    summary="Issue a read-only dashboard viewer credential for this session",
)
def create_viewer_grant(
    session_id: UUID, principal: PrincipalDep, registry: Registry
) -> ViewerGrantResponse:
    authorize_session(principal, session_id, ("owner",))
    credential = registry.issue_viewer_credential(session_id)
    return ViewerGrantResponse(session_id=session_id, credential=credential)


@router.post(
    "/sessions/{session_id}/end",
    response_model=SessionResponse,
    responses=_AUTH_ERRORS,
    summary="End the session and revoke all of its credentials",
)
def end_session(
    session_id: UUID,
    principal: PrincipalDep,
    registry: Registry,
    rooms: Rooms,
    store: Store,
    memory: Memory = None,
    ingestion: Ingestion = None,
) -> SessionResponse:
    authorize_session(principal, session_id, ("owner",))
    ended = registry.end_session(session_id)
    close_room_safely(rooms, ended.room_name, reason="session_ended")
    # Derived visual evidence of an ended session is deleted (idempotent).
    # Q&A history is unaffected (retention decision D9).
    purge_derived_evidence(session_id, store, memory, ingestion)
    return ended
