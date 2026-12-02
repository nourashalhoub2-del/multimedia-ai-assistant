"""History list endpoint (docs/api-contract.md §4.4)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.api.auth import LegacyPrincipalDep, authorize_session
from app.api.deps import get_memory_store
from app.core.exceptions import AppError
from app.schemas.history import HistoryListResponse
from app.services.storage.memory_store import SessionStore

router = APIRouter(tags=["history"])


@router.get(
    "/history",
    response_model=HistoryListResponse,
    summary="List past questions and answers for a session",
)
def list_history(
    session_id: UUID,
    principal: LegacyPrincipalDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
    store: Annotated[SessionStore, Depends(get_memory_store)] = ...,
) -> HistoryListResponse:
    authorize_session(principal, session_id, ("owner", "viewer"))
    try:
        return store.list_history(session_id, limit=limit, cursor=cursor)
    except ValueError as exc:
        raise AppError(str(exc)) from exc
