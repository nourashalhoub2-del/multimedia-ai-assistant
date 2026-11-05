"""MockVisionProcessor tests."""

from datetime import datetime, timezone

from app.services.vision.mock_processor import MockVisionProcessor
from tests.fixtures.evidence import SESSION_A


def test_process_frame_returns_valid_evidence() -> None:
    processor = MockVisionProcessor()
    evidence = processor.process_frame(
        SESSION_A,
        datetime(2026, 11, 5, 19, 30, 0, tzinfo=timezone.utc),
        b"fake-jpeg-bytes",
    )
    assert evidence.session_id == SESSION_A
    assert evidence.frame_id.version == 4
    assert evidence.detections[0].label == "door"


def test_process_frame_deterministic_for_same_input() -> None:
    processor = MockVisionProcessor()
    captured = datetime(2026, 11, 5, 19, 30, 0, tzinfo=timezone.utc)
    payload = b"same-payload"
    a = processor.process_frame(SESSION_A, captured, payload)
    b = processor.process_frame(SESSION_A, captured, payload)
    assert len(a.ocr_lines) == len(b.ocr_lines)
    if a.ocr_lines:
        assert a.ocr_lines[0].text == b.ocr_lines[0].text
