"""Test helper: build LiveKit Twirp errors across livekit-api versions.

livekit-api 1.x made ``status`` a required keyword argument. The app code only
reads ``.code`` (see ``app/services/livekit/room_control.py``), so the status
value is irrelevant to behaviour under test.
"""

from livekit.api.twirp_client import TwirpError as _TwirpError


def twirp_error(code: str, msg: str) -> _TwirpError:
    return _TwirpError(code, msg, status=500)
