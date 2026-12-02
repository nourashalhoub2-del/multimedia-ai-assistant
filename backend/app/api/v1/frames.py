"""Frame list endpoint (docs/api-contract.md §4.3)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.auth import LegacyPrincipalDep, authorize_session
from app.api.deps import get_memory_store
from app.core.exceptions import AppError
from app.schemas.frames import FramesListResponse
from app.services.storage.memory_store import SessionStore

router = APIRouter(tags=["frames"])


@router.get(
    "/frames",
    response_model=FramesListResponse,
    summary="List frame metadata for a session",
)
def list_frames(
    session_id: UUID,
    principal: LegacyPrincipalDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
    store: Annotated[SessionStore, Depends(get_memory_store)] = ...,
) -> FramesListResponse:
    authorize_session(principal, session_id, ("owner", "viewer"))
    try:
        return store.list_frames(session_id, limit=limit, cursor=cursor)
    except ValueError as exc:
        raise AppError(str(exc)) from exc
