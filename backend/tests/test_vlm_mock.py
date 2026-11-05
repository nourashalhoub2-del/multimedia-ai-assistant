"""MockVlmProvider and factory tests."""

from datetime import datetime, timezone
from uuid import UUID

import pytest

from app.config import Settings
from app.core.exceptions import AppError
from app.schemas.evidence import Uncertainty
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.vlm.factory import create_vlm_provider
from app.services.vlm.mock_provider import MockVlmProvider
from tests.fixtures.evidence import SESSION_A, sample_evidence


def _context(
    question: str,
    *,
    frames: list[EvidenceFrame] | None = None,
    language: str = "en",
) -> QuestionContext:
    return QuestionContext(
        session_id=SESSION_A,
        question_text=question,
        language=language,  # type: ignore[arg-type]
        evidence_frames=frames or [],
    )


def _frame(relevance: float | None = None, ocr_text: str = "EXIT") -> EvidenceFrame:
    return EvidenceFrame.from_frame_evidence(
        sample_evidence(ocr_text=ocr_text),
        relevance_score=relevance,
    )


def test_empty_evidence_high_uncertainty() -> None:
    provider = MockVlmProvider()
    draft = provider.generate_answer(_context("What did the sign say?"))
    assert draft.uncertainty.level == "high"
    assert draft.evidence_refs == []
    assert "not sure" in draft.answer_text.lower()


def test_ocr_sign_question_low_uncertainty() -> None:
    provider = MockVlmProvider(ocr_confidence_threshold=0.75)
    draft = provider.generate_answer(
        _context("What did the sign say?", frames=[_frame()])
    )
    assert draft.uncertainty.level == "low"
    assert "EXIT" in draft.answer_text
    assert draft.evidence_refs[0].ocr_snippets == ["EXIT"]


def test_ocr_low_confidence_medium_uncertainty() -> None:
    fe = sample_evidence(ocr_text="EXIT")
    fe.ocr_lines[0].confidence = 0.5
    frame = EvidenceFrame.from_frame_evidence(fe)
    provider = MockVlmProvider(ocr_confidence_threshold=0.75)
    draft = provider.generate_answer(
        _context("What did the sign say?", frames=[frame])
    )
    assert draft.uncertainty.level == "medium"


def test_detection_front_question() -> None:
    provider = MockVlmProvider(detection_confidence_threshold=0.6)
    draft = provider.generate_answer(
        _context("What is in front of me?", frames=[_frame()])
    )
    assert "door" in draft.answer_text.lower()
    assert draft.evidence_refs[0].detection_labels == ["door"]


def test_no_match_high_uncertainty() -> None:
    fe = sample_evidence(ocr_text="HELLO")
    frame = EvidenceFrame.from_frame_evidence(fe)
    provider = MockVlmProvider()
    draft = provider.generate_answer(
        _context("What color is the car?", frames=[frame])
    )
    assert draft.uncertainty.level == "high"


def test_factory_returns_mock_provider() -> None:
    settings = Settings(VLM_PROVIDER="mock")
    provider = create_vlm_provider(settings)
    assert isinstance(provider, MockVlmProvider)


def test_factory_rejects_unknown_provider() -> None:
    settings = Settings(VLM_PROVIDER="hf")
    with pytest.raises(AppError, match="not available"):
        create_vlm_provider(settings)


def test_deterministic_same_context() -> None:
    provider = MockVlmProvider()
    ctx = _context("What did the sign say?", frames=[_frame()])
    a = provider.generate_answer(ctx)
    b = provider.generate_answer(ctx)
    assert a.answer_text == b.answer_text
    assert a.uncertainty.level == b.uncertainty.level
