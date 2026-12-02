"""JWT for the server-side frame sampler participant (subscribe-only, Task 27)."""

from __future__ import annotations

from datetime import timedelta

from livekit.api import AccessToken, VideoGrants

from app.config import Settings
from app.services.livekit.session_binding import parse_assist_room


def sampler_participant_identity(room_name: str) -> str:
    parsed = parse_assist_room(room_name)
    return f"sampler-{parsed.session_id}"


def create_sampler_join_token(settings: Settings, room_name: str, *, ttl: timedelta) -> str:
    """Issue a short-lived subscribe-only token for the backend sampler."""
    identity = sampler_participant_identity(room_name)
    grants = VideoGrants(
        room_join=True,
        room=room_name,
        can_publish=False,
        can_subscribe=True,
        can_publish_data=False,
    )
    return (
        AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_ttl(ttl)
        .with_grants(grants)
        .to_jwt()
    )