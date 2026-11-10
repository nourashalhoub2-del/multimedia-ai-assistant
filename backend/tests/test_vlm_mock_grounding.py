"""Regression tests: the mock VLM must not answer with a different sign/object.

Found by probing target-workflow step 4 ("where/when was X seen?"): the mock
treated every OCR line as an equal match whenever the question had reading
intent, so "When did you see the EXIT sign?" was answered "ROOM 204" with LOW
uncertainty. These tests pin the fix. They exercise the deterministic MOCK only;
they are not evidence of real OCR/VLM quality.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.schemas.evidence import ObjectDetection
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.mock_provider import MockVlmProvider
from tests.fixtures.evidence import SESSION_A, sample_evidence

T0 = datetime(2026, 11, 9, 10, 0, tzinfo=timezone.utc)


def _frame(text: str, minutes: int, confidence: float = 0.91) -> EvidenceFrame:
    evidence = sample_evidence(frame_id=uuid4(), captured_at=T0 + timedelta(minutes=minutes), ocr_text=text)
    evidence.ocr_lines[0].confidence = confidence
    evidence.detections = []
    return EvidenceFrame.from_frame_evidence(evidence)


def _ask(question: str, frames: list[EvidenceFrame]):
    # The question service passes frames newest first.
    ordered = sorted(frames, key=lambda f: f.captured_at, reverse=True)
    context = QuestionContext(
        session_id=SESSION_A, question_text=question, language="en", evidence_frames=ordered
    )
    return MockVlmProvider().generate_answer(context)


SIGNS = [_frame("EXIT", 0), _frame("ROOM 204", 5)]


def test_named_sign_beats_newer_unrelated_sign() -> None:
    draft = _ask("What did the EXIT sign say?", SIGNS)
    assert "EXIT" in draft.answer_text and "204" not in draft.answer_text
    assert draft.evidence_refs[0].ocr_snippets == ["EXIT"]


def test_when_question_uses_the_named_sign_and_its_capture_time() -> None:
    draft = _ask("When did you see the EXIT sign?", SIGNS)
    assert draft.answer_text == "I most recently saw a sign saying EXIT at 10:00 UTC."
    assert draft.uncertainty.level == "low"
    assert draft.evidence_refs[0].captured_at == T0


def test_when_question_picks_the_most_recent_sighting() -> None:
    draft = _ask("When did you last see EXIT?", [_frame("EXIT", 0), _frame("EXIT", 7), _frame("ROOM 204", 9)])
    assert draft.answer_text.endswith("at 10:07 UTC.")


def test_where_question_never_implies_a_location() -> None:
    draft = _ask("Where was the EXIT sign?", SIGNS)
    assert draft.answer_text == "I saw a sign saying EXIT at 10:00 UTC, but I cannot tell where it was."
    assert draft.uncertainty.level == "medium"
    assert draft.uncertainty.reason_code == "location_unknown"


@pytest.mark.parametrize(
    "question",
    ["When did you see the PHARMACY sign?", "Where was the PHARMACY sign?", "When did you last see a bus?"],
)
def test_unseen_named_thing_gives_high_uncertainty_not_another_sign(question: str) -> None:
    draft = _ask(question, SIGNS)
    assert draft.uncertainty.level == "high"
    assert draft.evidence_refs == []
    assert "EXIT" not in draft.answer_text and "204" not in draft.answer_text


def test_generic_sign_question_still_answers_best_reading() -> None:
    draft = _ask("What does the sign say?", [_frame("EXIT", 0, 0.95), _frame("ROOM 204", 5, 0.80)])
    assert "EXIT" in draft.answer_text  # highest confidence when nothing is named


def test_whole_word_matching_avoids_substring_false_positives() -> None:
    # "exit" must not match inside "exiting"; single letters never count as a mention.
    assert _ask("When was I exiting the hall?", [_frame("EXIT", 0)]).uncertainty.level == "high"
    assert _ask("When did you see A?", [_frame("A", 0)]).uncertainty.level == "high"


def test_low_confidence_named_sighting_is_medium() -> None:
    draft = _ask("When did you see the EXIT sign?", [_frame("EXIT", 0, 0.4)])
    assert draft.uncertainty.level == "medium"


def test_detection_when_and_where() -> None:
    evidence = sample_evidence(frame_id=uuid4(), captured_at=T0 + timedelta(minutes=3), ocr_text="X")
    evidence.ocr_lines = []
    evidence.detections = [
        ObjectDetection(label="door", confidence=0.8, bbox=sample_evidence().detections[0].bbox)
    ]
    frame = EvidenceFrame.from_frame_evidence(evidence)
    when = _ask("When did you see a door?", [frame])
    assert when.answer_text == "I most recently saw a door at 10:03 UTC."
    where = _ask("Where was the door?", [frame])
    assert where.uncertainty.reason_code == "location_unknown" and where.uncertainty.level == "medium"


def test_end_to_end_probe_scenario_over_http(secure_client: TestClient, memory_store: MemoryStore) -> None:
    body = secure_client.post(
        "/api/v1/sessions", json={"consent": {"policy_version": "t", "camera": True}}
    ).json()
    sid = body["session"]["session_id"]
    headers = {"Authorization": f"Bearer {body['credential']['access_token']}"}
    for text, minutes in (("EXIT", 0), ("ROOM 204", 5)):
        memory_store.add_frame(
            sample_evidence(session_id=UUID(sid), frame_id=uuid4(), captured_at=T0 + timedelta(minutes=minutes), ocr_text=text)
        )
    response = secure_client.post(
        "/api/v1/questions",
        json={"session_id": sid, "question_text": "When did you see the EXIT sign?", "language": "en"},
        headers=headers,
    )
    assert response.status_code == 200
    answer = response.json()
    assert answer["answer_text"] == "I most recently saw a sign saying EXIT at 10:00 UTC."
    assert answer["evidence_refs"][0]["ocr_snippets"] == ["EXIT"]
    assert "safe" not in answer["answer_text"].lower()
