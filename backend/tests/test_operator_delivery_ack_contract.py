"""Helper -> phone messages travel only on the session's LiveKit data channel.

The backend never stores or forwards the text. The phone answers an accepted
message with a receipt that carries ids only (never the text), so the helper
can show "Delivered". Only that session's viewer may get the operator grant
(see test_livekit_operator_grants.py); the operator grant has no camera/mic.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from app.services.livekit.token import _video_grants_for_role

_REPO = Path(__file__).resolve().parents[2]
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


def _contract() -> dict:
    return json.loads((_REPO / "tests" / "fixtures" / "livekit_data_contract.json").read_text(encoding="utf-8"))


def test_receipt_carries_ids_only() -> None:
    ack = _contract()["operator_message_ack_valid"]
    assert set(ack) == {"schema_version", "event", "session_id", "message_id", "ts"}
    assert ack["event"] == "operator_message_ack"
    assert "text" not in ack and "spoken" not in json.dumps(ack)
    assert _UUID.match(ack["session_id"]) and _UUID.match(ack["message_id"])


def test_receipt_matches_the_message_it_acknowledges() -> None:
    contract = _contract()
    ack, message = contract["operator_message_ack_valid"], contract["operator_message_with_message_id"]
    assert ack["session_id"] == message["session_id"]
    assert ack["message_id"] == message["message_id"]


def test_message_payload_itself_still_has_no_receipt_fields() -> None:
    message = _contract()["operator_message_valid"]
    assert "ack" not in message and "delivered" not in message


def test_helper_may_send_text_but_never_camera_or_microphone() -> None:
    grants = _video_grants_for_role("operator", "assist-room")
    assert grants.can_publish_data is True
    assert grants.can_publish is False
    assert grants.room == "assist-room"
