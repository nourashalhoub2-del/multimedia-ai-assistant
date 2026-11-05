"""Unit tests for LiveKit room naming and configuration."""

from uuid import UUID

from app.config import Settings
from app.services.livekit.token import derive_room_name, livekit_is_configured

SESSION = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")


def test_derive_room_name_default_assist_session() -> None:
    assert derive_room_name(SESSION, None) == f"assist-{SESSION}"
    assert derive_room_name(SESSION, "  ") == f"assist-{SESSION}"


def test_derive_room_name_explicit() -> None:
    assert derive_room_name(SESSION, "my-room") == "my-room"


def test_livekit_is_configured_requires_all_fields() -> None:
    assert not livekit_is_configured(Settings())
    assert livekit_is_configured(
        Settings(
            LIVEKIT_API_KEY="k",
            LIVEKIT_API_SECRET="s",
            LIVEKIT_URL="wss://x",
        )
    )
