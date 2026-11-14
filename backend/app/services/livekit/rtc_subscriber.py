"""LiveKit RTC video subscription (optional ``livekit`` package).

The backend ``requirements.txt`` currently includes ``livekit-api`` (JWT only), not the
RTC client used to join rooms and subscribe to remote video tracks. Installing
``livekit>=0.x`` needs team approval (Task 27 stop condition).

This module probes importability and documents the gap; no network join is attempted here.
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
