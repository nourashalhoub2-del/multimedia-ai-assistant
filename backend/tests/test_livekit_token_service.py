"""Unit tests for LiveKit room naming and configuration.

v0.1 accepted an explicit caller room name; rooms are now always server-derived.
"""

from uuid import UUID

from app.config import Settings
from app.services.livekit.token import _video_grants_for_role, livekit_is_configured
from app.services.sessions.registry import derive_room_name

SESSION = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")


def test_derive_room_name_default_assist_session() -> None:
    assert derive_room_name(SESSION) == f"assist-{SESSION}"


def test_derive_room_name_is_server_controlled() -> None:
    # No caller-supplied room override exists; only the server-side consent generation.
    import inspect

    import pytest

    assert list(inspect.signature(derive_room_name).parameters) == ["session_id", "generation"]
    assert derive_room_name(SESSION, 0) == f"assist-{SESSION}"
    assert derive_room_name(SESSION, 3) == f"assist-{SESSION}-g3"
    with pytest.raises(ValueError):
        derive_room_name(SESSION, -1)


def test_operator_grants_publish_data_without_av() -> None:
    grants = _video_grants_for_role("operator", "assist-test-room")
    assert grants.can_publish is False
    assert grants.can_publish_data is True
    assert grants.can_subscribe is True
    assert grants.can_publish_sources == []


def test_viewer_grants_are_receive_only() -> None:
    grants = _video_grants_for_role("viewer", "assist-test-room")
    assert grants.can_publish is False
    assert grants.can_publish_data is False


def test_publisher_grants_av_and_data_unchanged() -> None:
    grants = _video_grants_for_role(
        "publisher", "assist-test-room", publish_sources=["camera"]
    )
    assert grants.can_publish is True
    assert grants.can_publish_data is True
    assert grants.can_subscribe is True
    assert grants.can_publish_sources == ["camera"]


def test_livekit_is_configured_requires_all_fields() -> None:
    assert not livekit_is_configured(Settings(_env_file=None))
    assert livekit_is_configured(
        Settings(
            _env_file=None,
            LIVEKIT_API_KEY="k",
            LIVEKIT_API_SECRET="s",
            LIVEKIT_URL="wss://x",
        )
    )
