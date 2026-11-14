"""Task 60 — bidirectional LiveKit data contract (offline, no server).

Contract-level only: JSON fixtures shared with dashboard + Flutter tests.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
_FIXTURES = _REPO / "tests" / "fixtures" / "livekit_data_contract.json"

SESSION_A = "11111111-1111-4111-8111-111111111111"
_MAX_TEXT = 500
_MAX_AGE = timedelta(minutes=10)
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


@pytest.fixture(scope="module")
def contracts() -> dict:
    return json.loads(_FIXTURES.read_text(encoding="utf-8"))


def _parse_operator_message(
    payload: dict,
    *,
    expected_session_id: str,
    now: datetime,
) -> dict | None:
    """Offline mirror of dashboard ``parseOperatorMessage`` (not LiveKit)."""
    if payload.get("schema_version") != 1:
        return None
    if payload.get("event") != "operator_message":
        return None
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not _UUID_RE.match(session_id.strip()):
        return None
    if session_id.strip().lower() != expected_session_id.strip().lower():
        return None
    body = payload.get("text")
    if not isinstance(body, str) or not body.strip() or len(body) > _MAX_TEXT:
        return None
    ts = payload.get("ts")
    if not isinstance(ts, str):
        return None
    try:
        ts_dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    age = now - ts_dt.astimezone(timezone.utc)
    if age < timedelta(0) or age > _MAX_AGE:
        return None
    message_id = payload.get("message_id")
    if message_id is not None:
        if not isinstance(message_id, str) or not _UUID_RE.match(message_id.strip()):
            return None
    norm = session_id.strip().lower()
    if message_id is not None:
        dedupe_key = f"{norm}|operator_message|{message_id.strip().lower()}"
    else:
        dedupe_key = f"{norm}|operator_message|{ts}"
    return {
        "session_id": norm,
        "text": body.strip(),
        "dedupe_key": dedupe_key,
    }


class _EventDedupe:
    """Offline mirror of dashboard/mobile bounded dedupe sets."""

    def __init__(self, max_size: int = 256) -> None:
        self._max = max_size
        self._keys: set[str] = set()
        self._order: list[str] = []

    def accept(self, key: str) -> bool:
        if key in self._keys:
            return False
        self._keys.add(key)
        self._order.append(key)
        while len(self._order) > self._max:
            old = self._order.pop(0)
            self._keys.discard(old)
        return True

    def reset(self) -> None:
        self._keys.clear()
        self._order.clear()


def test_operator_message_contract_fields(contracts: dict) -> None:
    op = contracts["operator_message_valid"]
    assert op["schema_version"] == 1
    assert op["event"] == "operator_message"
    assert op["session_id"] == SESSION_A
    assert 0 < len(str(op["text"])) <= 500


def test_question_submitted_contract_fields(contracts: dict) -> None:
    q = contracts["question_submitted_valid"]
    assert q["event"] == "question_submitted"
    assert q["language"] in ("en", "ar")
    assert isinstance(q["voice"], bool)


def test_cross_session_fixture_differs(contracts: dict) -> None:
    assert contracts["operator_message_wrong_session"]["session_id"] != SESSION_A


def test_no_answer_text_in_operator_payload(contracts: dict) -> None:
    op = contracts["operator_message_valid"]
    assert "answer_text" not in op
    assert "credential" not in op


def test_parse_valid_operator_round_trip(contracts: dict) -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    parsed = _parse_operator_message(
        contracts["operator_message_valid"], expected_session_id=SESSION_A, now=now
    )
    assert parsed is not None
    assert parsed["text"] == "Please move slightly left"


def test_rejects_wrong_session(contracts: dict) -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    assert (
        _parse_operator_message(
            contracts["operator_message_wrong_session"], expected_session_id=SESSION_A, now=now
        )
        is None
    )


def test_rejects_bad_schema_version(contracts: dict) -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    assert (
        _parse_operator_message(
            contracts["operator_message_bad_schema"], expected_session_id=SESSION_A, now=now
        )
        is None
    )


def test_rejects_stale_timestamp(contracts: dict) -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    assert (
        _parse_operator_message(
            contracts["operator_message_stale_ts"], expected_session_id=SESSION_A, now=now
        )
        is None
    )


def test_rejects_oversized_text() -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    payload = {
        "schema_version": 1,
        "event": "operator_message",
        "session_id": SESSION_A,
        "text": "x" * (_MAX_TEXT + 1),
        "ts": "2026-11-13T20:00:00.000Z",
    }
    assert _parse_operator_message(payload, expected_session_id=SESSION_A, now=now) is None


def test_duplicate_dedupe_key_stable(contracts: dict) -> None:
    now = datetime(2026, 11, 13, 20, 0, 15, tzinfo=timezone.utc)
    a = _parse_operator_message(
        contracts["operator_message_duplicate_pair"], expected_session_id=SESSION_A, now=now
    )
    b = _parse_operator_message(
        contracts["operator_message_duplicate_pair"], expected_session_id=SESSION_A, now=now
    )
    assert a is not None and b is not None
    assert a["dedupe_key"] == b["dedupe_key"]


def test_malformed_payload_types() -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    assert _parse_operator_message({"event": "operator_message"}, expected_session_id=SESSION_A, now=now) is None


def test_no_delivery_ack_field_in_contract(contracts: dict) -> None:
    """Receipt/ack semantics are not implemented — payloads must not imply delivery."""
    op = contracts["operator_message_valid"]
    assert "delivered" not in op
    assert "ack" not in op
    assert "access_token" not in op
    assert "credential" not in op


def test_message_id_dedupe_differs_at_same_timestamp(contracts: dict) -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    a = _parse_operator_message(
        contracts["operator_message_same_ts_different_id_a"], expected_session_id=SESSION_A, now=now
    )
    b = _parse_operator_message(
        contracts["operator_message_same_ts_different_id_b"], expected_session_id=SESSION_A, now=now
    )
    assert a is not None and b is not None
    assert a["dedupe_key"] != b["dedupe_key"]


def test_message_id_fixture_parses(contracts: dict) -> None:
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    parsed = _parse_operator_message(
        contracts["operator_message_with_message_id"], expected_session_id=SESSION_A, now=now
    )
    assert parsed is not None
    assert "33333333-3333-4333-8333-333333333333" in parsed["dedupe_key"]


def test_dedupe_replay_after_reconnect_replays_same_key(contracts: dict) -> None:
    """After dispose/reset, dedupe state is empty — LiveKit replay may surface again (documented)."""
    now = datetime(2026, 11, 13, 20, 0, 5, tzinfo=timezone.utc)
    parsed = _parse_operator_message(
        contracts["operator_message_valid"], expected_session_id=SESSION_A, now=now
    )
    assert parsed is not None
    dedupe = _EventDedupe()
    assert dedupe.accept(parsed["dedupe_key"])
    assert not dedupe.accept(parsed["dedupe_key"])
    dedupe.reset()
    assert dedupe.accept(parsed["dedupe_key"])


def test_dedupe_bounded_capacity_evicts_oldest() -> None:
    dedupe = _EventDedupe(max_size=2)
    assert dedupe.accept("a")
    assert dedupe.accept("b")
    assert not dedupe.accept("a")  # still remembered
    assert dedupe.accept("c")  # evicts "a"
    assert dedupe.accept("a")
