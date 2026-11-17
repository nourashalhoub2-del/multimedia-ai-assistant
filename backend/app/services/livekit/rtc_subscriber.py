"""LiveKit RTC package probe (Task 27).

Room join and track subscription live in ``room_subscriber.py`` and
``rtc_video_track.py`` when ``livekit`` is installed (see ``requirements.txt``).
"""

from __future__ import annotations


class LiveKitRtcUnavailable(RuntimeError):
    """RTC client package not installed or not approved."""


def require_livekit_rtc_package() -> None:
    try:
        import livekit.rtc  # noqa: F401
    except ImportError as exc:
        raise LiveKitRtcUnavailable(
            "The LiveKit RTC client (``livekit.rtc``) is not installed. The backend "
            "may have ``livekit-api`` / JWT helpers only. Real video-track subscription "
            "is NOT VERIFIED until the RTC dependency is approved and added to "
            "requirements.txt."
        ) from exc
