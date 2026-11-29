"""LiveKit access token issuance (docs/api-contract.md §4.1, docs/session-auth-contract.md).

Enforced (session-bound) mode:
  * room is always ``assist-{session_id}`` (server-derived, never caller-selected);
  * identity is server-derived from the credential;
  * owner credentials may only obtain ``publisher`` grants; viewer credentials
    may obtain ``viewer`` (subscribe-only) or ``operator`` (data/RPC publish, no A/V);
  * publisher grants require camera + live_stream consent, and the microphone
    source is granted only with microphone consent;
  * token TTL never exceeds the remaining credential lifetime;
  * issuance is refused unless MEDIA_STREAMING_ENABLED=true.

There is no unauthenticated issuance path: SESSION_AUTH_MODE=legacy never
covers LiveKit (real media).
"""

from __future__ import annotations

from datetime import datetime, timedelta

from livekit.api import AccessToken, VideoGrants

from app.config import Settings
from app.core.exceptions import ForbiddenError, ServiceUnavailableError
from app.schemas.livekit import LiveKitRole, LiveKitTokenCreate, LiveKitTokenResponse
from app.schemas.sessions import ConsentRecord
from app.services.sessions.registry import Principal

_VIEWER_TOKEN_ROLES: frozenset[LiveKitRole] = frozenset({"viewer", "operator"})


def derive_participant_identity(principal: Principal) -> str:
    if principal.role == "owner":
        return f"mobile-{principal.session_id}"
    return f"dashboard-{principal.session_id}-{principal.credential_id.hex[:12]}"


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


def _video_grants_for_role(
    role: LiveKitRole, room: str, publish_sources: list[str] | None = None
) -> VideoGrants:
    """Grants verified against LiveKit SDK VideoGrants (task 28).

    ``operator``: data/RPC only — subscribe + ``can_publish_data``, no A/V publish.
    """
    if role == "publisher":
        can_publish = True
        can_publish_data = True
        sources = list(publish_sources or [])
    elif role == "operator":
        can_publish = False
        can_publish_data = True
        sources = []
    else:
        can_publish = False
        can_publish_data = False
        sources = []
    return VideoGrants(
        room_join=True,
        room=room,
        can_publish=can_publish,
        can_subscribe=True,
        can_publish_data=can_publish_data,
        can_publish_sources=sources,
    )


def _sign(
    settings: Settings, identity: str, ttl: timedelta, grants: VideoGrants
) -> str:
    return (
        AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_ttl(ttl)
        .with_grants(grants)
        .to_jwt()
    )


def create_session_livekit_token(
    body: LiveKitTokenCreate,
    principal: Principal,
    consent: ConsentRecord,
    settings: Settings,
    now: datetime,
    room_name: str,
) -> LiveKitTokenResponse:
    """Session-bound issuance; caller must already be authorized for body.session_id.

    ``now`` must come from the same clock that set ``principal.expires_at``.
    """
    if principal.role == "owner":
        if body.role != "publisher":
            raise ForbiddenError(
                "An owner credential may only request publisher tokens.",
                error="role_not_permitted",
            )
    elif principal.role == "viewer":
        if body.role not in _VIEWER_TOKEN_ROLES:
            raise ForbiddenError(
                "A viewer credential may only request viewer or operator tokens.",
                error="role_not_permitted",
            )
    else:
        raise ForbiddenError("Unsupported credential role.", error="role_not_permitted")

    # Current consent-generation room from the registry (never caller-selected).
    room = room_name
    if not settings.backend_live_anonymization_enabled and consent.policy_version == "backend-live-anonymization-v1":
        raise ServiceUnavailableError("Privacy prototype is disabled; unprotected fallback is forbidden.", error="privacy_unavailable")
    if settings.backend_live_anonymization_enabled:
        from app.services.livekit.privacy_rooms import rooms, require_consent
        require_consent(consent)
        room = rooms(room_name)[0 if body.role == "publisher" else 1]
    if not room.startswith(f"assist-{principal.session_id}"):
        raise ForbiddenError("Room is not bound to this session.", error="room_not_permitted")
    if body.room_name is not None and body.room_name.strip() not in ("", room):
        raise ForbiddenError(
            "room_name is derived by the server and cannot be selected.",
            error="room_not_permitted",
        )

    identity = derive_participant_identity(principal)
    if body.participant_identity is not None and body.participant_identity != identity:
        raise ForbiddenError(
            "participant_identity is derived by the server and cannot be selected.",
            error="identity_not_permitted",
        )

    if not (consent.camera and consent.live_stream):
        raise ForbiddenError(
            "Camera and live stream consent are required before streaming.",
            error="consent_required",
        )

    if not settings.media_streaming_enabled:
        raise ServiceUnavailableError(
            "Media streaming is disabled on this server until its security "
            "requirements are approved (MEDIA_STREAMING_ENABLED=false).",
            error="streaming_disabled",
        )

    publish_sources = ["camera"]
    if consent.microphone:
        publish_sources.append("microphone")

    _require_livekit_config(settings)
    ttl = min(
        timedelta(seconds=settings.livekit_token_ttl_seconds),
        principal.expires_at - now,
    )
    if ttl <= timedelta(0):
        raise ForbiddenError("Session credential has no remaining lifetime.")
    sources = publish_sources if body.role == "publisher" else None
    token = _sign(
        settings,
        identity,
        ttl,
        _video_grants_for_role(body.role, room, sources),
    )
    return LiveKitTokenResponse(
        token=token,
        room_name=room,
        livekit_url=settings.livekit_url.strip(),
        expires_at=now + ttl,
    )
