"""Schema validation tests."""

from datetime import datetime, timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.schemas.evidence import BoundingBox, FrameEvidence, Uncertainty
from app.schemas.questions import QuestionCreate

SESSION = UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")
NOT_V4 = UUID("00000000-0000-0000-0000-000000000001")


def test_bounding_box_rejects_inverted_coordinates() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x_min=0.5, y_min=0.1, x_max=0.2, y_max=0.3)


def test_frame_evidence_requires_uuid_v4() -> None:
    with pytest.raises(ValidationError):
        FrameEvidence(
            frame_id=NOT_V4,
            session_id=SESSION,
            captured_at=datetime.now(timezone.utc),
            ocr_lines=[],
            detections=[],
        )


def test_question_create_accepts_valid_payload() -> None:
    q = QuestionCreate(
        session_id=SESSION,
        question_text="What did the sign say?",
        language="en",
    )
    assert q.language == "en"


def test_uncertainty_levels() -> None:
    u = Uncertainty(level="high", message="Not sure.")
    assert u.level == "high"
