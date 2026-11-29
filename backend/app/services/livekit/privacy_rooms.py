"""Disabled-by-default prototype: disjoint grants, no client-selected room names."""
from datetime import timedelta

from livekit.api import AccessToken, VideoGrants

from app.core.exceptions import ForbiddenError
from app.services.livekit.session_binding import parse_assist_room
from app.services.livekit.room_control import LiveKitRoomController, RoomControlError

POLICY = "backend-live-anonymization-v1"


class PrivacyRoomController(LiveKitRoomController):
    def close_room(self, room_name, *, reason):
        canonical = canonical_room(room_name)
        failure = None
        # Retire/attempt BOTH rooms, even when one DeleteRoom fails; base retries each.
        for name in (*rooms(canonical), canonical):
            try:
                super().close_room(name, reason=reason)
            except RoomControlError as exc:
                failure = exc
        if failure:
            raise failure


def rooms(canonical: str) -> tuple[str, str]:
    parse_assist_room(canonical)
    return canonical + "-raw", canonical + "-view"


def canonical_room(room: str) -> str:
    result = room.removesuffix("-raw").removesuffix("-view")
    parse_assist_room(result)
    if room not in (result, *rooms(result)):
        raise ValueError("Invalid privacy room")
    return result


def require_consent(consent) -> None:
    if not (consent.policy_version == POLICY and consent.camera and consent.live_stream):
        raise ForbiddenError("Explicit local-original-processing consent required.", error="consent_required")


def worker_token(settings, canonical: str, *, output: bool, microphone: bool = False) -> str:
    room = rooms(canonical)[int(output)]
    grants = VideoGrants(room_join=True, room=room, can_subscribe=True,
                         can_publish=output, can_publish_data=True,
                         can_publish_sources=(["camera"]+(["microphone"] if microphone else [])) if output else [])
    return (AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
            .with_identity("privacy-worker").with_ttl(timedelta(minutes=10))
            .with_grants(grants).to_jwt())
