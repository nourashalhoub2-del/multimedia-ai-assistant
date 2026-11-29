"""Room controller selection (LIVEKIT_ROOM_CONTROL=none|livekit)."""

from __future__ import annotations

from app.config import Settings
from app.services.livekit.room_control import (
    LiveKitApiRoomService,
    LiveKitRoomController,
    NoLiveKitRoomController,
    RoomController,
)
from app.services.livekit.token import livekit_is_configured

UNVERIFIED_MESSAGE = (
    "LIVEKIT_ROOM_CONTROL=livekit is only permitted when APP_ENV is development/test: "
    "the controller has not been verified against a real self-hosted LiveKit server (D6)."
)


def validate_room_control(settings: Settings) -> None:
    if settings.livekit_room_control != "livekit":
        return
    if not settings.is_local_environment:
        raise RuntimeError(UNVERIFIED_MESSAGE)
    if not livekit_is_configured(settings):
        raise RuntimeError(
            "LIVEKIT_ROOM_CONTROL=livekit requires LIVEKIT_URL, LIVEKIT_API_KEY and "
            "LIVEKIT_API_SECRET."
        )


def create_room_controller(settings: Settings) -> RoomController:
    validate_room_control(settings)
    if settings.livekit_room_control != "livekit":
        return NoLiveKitRoomController()

    url = settings.livekit_url.strip()
    key = settings.livekit_api_key.strip()
    secret = settings.livekit_api_secret.strip()
    timeout = settings.livekit_room_control_timeout_seconds

    controller = LiveKitRoomController
    if settings.backend_live_anonymization_enabled:
        from app.services.livekit.privacy_rooms import PrivacyRoomController
        controller = PrivacyRoomController
    return controller(
        lambda: LiveKitApiRoomService(url, key, secret, timeout_seconds=timeout),
        timeout_seconds=timeout,
        max_pending=settings.livekit_room_control_max_pending,
        # one owner/publisher plus the maximum number of viewer grants
        max_participants=1 + settings.max_viewer_grants_per_session,
        # Backoff per pending close; the retry worker runs every RETRY_INTERVAL.
        retry_base_seconds=float(settings.livekit_room_control_retry_interval_seconds),
        retry_max_seconds=900.0,
    )
