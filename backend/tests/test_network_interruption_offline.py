"""Task 62 / T17 — offline documentation of interruption behavior (no LiveKit server)."""

from __future__ import annotations

import json
from pathlib import Path

_REPO = Path(__file__).resolve().parents[2]
_BEHAVIOR = _REPO / "docs" / "architecture" / "task62-network-interruption-behavior.md"


def test_task62_behavior_doc_exists() -> None:
    assert _BEHAVIOR.is_file()
    text = _BEHAVIOR.read_text(encoding="utf-8")
    assert "T17" in text
    assert "401" in text
    assert "message_id" in text


def test_operator_legacy_ts_dedupe_fixture_still_valid() -> None:
    fixtures = json.loads((_REPO / "tests" / "fixtures" / "livekit_data_contract.json").read_text())
    assert "message_id" not in fixtures["operator_message_valid"]
    assert fixtures["operator_message_with_message_id"]["message_id"]


def test_no_delivery_ack_in_operator_contract() -> None:
    fixtures = json.loads((_REPO / "tests" / "fixtures" / "livekit_data_contract.json").read_text())
    op = fixtures["operator_message_valid"]
    assert "ack" not in op and "delivered" not in op