"""LiveKit access token issuance (docs/api-contract.md §4.1).

Room naming (v0.1 proposed convention, matches contract example):
  When ``room_name`` is omitted, the backend derives ``assist-{session_id}``.
  Team workshop may change this; clients should use ``room_name`` from the response.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from livekit.api import AccessToken, VideoGrants

from app.config import Settings
from app.core.datetime_utils import utc_now
from app.core.exceptions import ServiceUnavailableError
from app.schemas.livekit import LiveKitTokenCreate, LiveKitTokenResponse, LiveKitRole


def derive_room_name(session_id: UUID, room_name: str | None) -> str:
    if room_name is not None and room_name.strip():
        return room_name.strip()
    return f"assist-{session_id}"


def livekit_is_configured(settings: Settings) -> bool:
    return bool(
        settings.livekit_api_key.strip()
        and settings.livekit_api_secret.strip()
        and settings.livekit_url.strip()
    )


def _require_livekit_config(settings: Settings) -> None:
    if not livekit_is_configured(settings):
        raise ServiceUnavailableError(
            "LiveKit is not configured. Set LIVEKIT_API_KEY, LIVEKIT_API_SECRET, "
            "and LIVEKIT_URL environment variables to issue tokens."
        )


def _video_grants_for_role(role: LiveKitRole, room: str) -> VideoGrants:
    can_publish = role == "publisher"
    return VideoGrants(
        room_join=True,
        room=room,
        can_publish=can_publish,
        can_subscribe=True,
        can_publish_data=can_publish,
    )


def create_livekit_token(
    body: LiveKitTokenCreate,
    settings: Settings,
) -> LiveKitTokenResponse:
    _require_livekit_config(settings)
    room = derive_room_name(body.session_id, body.room_name)
    ttl = timedelta(seconds=settings.livekit_token_ttl_seconds)
    expires_at = utc_now() + ttl

    token = (
        AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(body.participant_identity)
        .with_ttl(ttl)
        .with_grants(_video_grants_for_role(body.role, room))
        .to_jwt()
    )

    return LiveKitTokenResponse(
        token=token,
        room_name=room,
        livekit_url=settings.livekit_url.strip(),
        expires_at=expires_at,
    )
