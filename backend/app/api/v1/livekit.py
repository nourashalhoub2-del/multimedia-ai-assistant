"""LiveKit token endpoint (docs/api-contract.md §4.1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.schemas.livekit import LiveKitTokenCreate, LiveKitTokenResponse
from app.services.livekit.token import create_livekit_token

router = APIRouter(tags=["livekit"])


@router.post(
    "/livekit/token",
    response_model=LiveKitTokenResponse,
    summary="Issue a LiveKit room access token",
)
def post_livekit_token(
    body: LiveKitTokenCreate,
    settings: Annotated[Settings, Depends(get_settings)] = ...,
) -> LiveKitTokenResponse:
    return create_livekit_token(body, settings)
