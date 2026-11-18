"""Bonus B-01 proactive change alerts — PROPOSED API, mounted only when
PROACTIVE_ALERTS_ENABLED=true (docs/api-additions-2026-11.md).

GET  /sessions/{session_id}/alerts?after_seq=N   owner or viewer of THIS session (polling)
PUT  /sessions/{session_id}/alerts/preferences    owner only; per-session on/off
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.auth import PrincipalDep, authorize_session
from app.api.deps import get_alert_service
from app.schemas.alerts import AlertListResponse, AlertPreferences
from app.schemas.errors import ErrorResponse
from app.services.alerts import ProactiveAlertService

router = APIRouter(tags=["alerts"])

AlertServiceDep = Annotated[ProactiveAlertService, Depends(get_alert_service)]
_ERRORS = {401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}


@router.get(
    "/sessions/{session_id}/alerts",
    response_model=AlertListResponse,
    responses=_ERRORS,
    summary="Poll this session's proactive change alerts (PROPOSED)",
)
def list_alerts(
    session_id: UUID,
    principal: PrincipalDep,
    alerts: AlertServiceDep,
    after_seq: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> AlertListResponse:
    authorize_session(principal, session_id, ("owner", "viewer"))
    events, next_after = alerts.list_alerts(session_id, after_seq=after_seq, limit=limit)
    return AlertListResponse(
        session_id=session_id,
        enabled=alerts.is_enabled(session_id),
        alerts=events,
        next_after_seq=next_after,
    )


@router.put(
    "/sessions/{session_id}/alerts/preferences",
    response_model=AlertPreferences,
    responses=_ERRORS,
    summary="Turn proactive alerts on or off for this session (owner only, PROPOSED)",
)
def set_alert_preferences(
    session_id: UUID,
    body: AlertPreferences,
    principal: PrincipalDep,
    alerts: AlertServiceDep,
) -> AlertPreferences:
    authorize_session(principal, session_id, ("owner",))
    alerts.set_enabled(session_id, body.enabled)
    return AlertPreferences(enabled=alerts.is_enabled(session_id))
