"""Tasks 51–52 — offline prep for real delivery verification (not LAN proof)."""

from __future__ import annotations

import json
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_FIXTURES = _REPO / "tests" / "fixtures" / "livekit_data_contract.json"


def test_operator_payload_ready_for_publishdata() -> None:
    fixtures = json.loads(_FIXTURES.read_text(encoding="utf-8"))
    valid = fixtures["operator_message_with_message_id"]
    assert valid["event"] == "operator_message"
    assert valid["message_id"]
    encoded = json.dumps(valid).encode("utf-8")
    assert len(encoded) < 1500
    assert b"credential" not in encoded
    assert b"access_token" not in encoded


def test_real_delivery_verification_steps_documented() -> None:
    proc = Path(_REPO / "docs/architecture/device-to-dashboard-integration-procedure.md")
    text = proc.read_text(encoding="utf-8")
    assert "Sequence C" in text
    assert "not delivery ack" in text.lower() or "not** delivery ack" in text