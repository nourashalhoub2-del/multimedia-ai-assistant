"""Integration tests for POST /questions."""

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.schemas.evidence import FrameEvidence
from app.services.storage.memory_store import MemoryStore
from tests.fixtures.evidence import SESSION_A, sample_evidence


def test_post_question_low_ocr_confidence_medium_uncertainty(
    client: TestClient, memory_store: MemoryStore
) -> None:
    evidence = sample_evidence()
    evidence.ocr_lines[0].confidence = 0.5
    memory_store.add_frame(evidence)
    response = client.post(
        "/api/v1/questions",
        json={
            "session_id": str(SESSION_A),
            "question_text": "What did the sign say?",
            "language": "en",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["uncertainty"]["level"] == "medium"
    assert "EXIT" in body["answer_text"]


def test_post_question_with_evidence(client: TestClient, memory_store: MemoryStore) -> None:
    memory_store.add_frame(sample_evidence())
    response = client.post(
        "/api/v1/questions",
        json={
            "session_id": str(SESSION_A),
            "question_text": "What did the sign say?",
            "language": "en",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["session_id"] == str(SESSION_A)
    assert body["language"] == "en"
    assert "EXIT" in body["answer_text"] or body["uncertainty"]["level"] == "high"
    assert "uncertainty" in body
    assert "created_at" in body
    assert body["created_at"].endswith("Z") or "+" in body["created_at"]
    if body["evidence_refs"]:
        assert body["evidence_refs"][0]["frame_id"]


def test_post_question_empty_evidence_high_uncertainty(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/questions",
        json={
            "session_id": str(SESSION_A),
            "question_text": "What color is the car?",
            "language": "en",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["uncertainty"]["level"] == "high"
    assert body["evidence_refs"] == []
    assert body["language"] == "en"


@pytest.mark.parametrize(
    ("language", "fragment"),
    [
        ("fr", "en"),
        ("ar", "not certified"),
    ],
)
def test_post_question_unsupported_language_mock_returns_422(
    client: TestClient, language: str, fragment: str
) -> None:
    response = client.post(
        "/api/v1/questions",
        json={
            "session_id": str(SESSION_A),
            "question_text": "Quel texte?",
            "language": language,
        },
    )
    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "unsupported_language"
    assert fragment.lower() in body["message"].lower()


def test_post_question_validation_errors(client: TestClient) -> None:
    response = client.post(
        "/api/v1/questions",
        json={
            "session_id": "not-a-uuid",
            "question_text": "",
            "language": "en",
        },
    )
    assert response.status_code == 422
    assert response.json()["error"] == "validation_error"


def test_naive_datetime_rejected_on_frame_evidence() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FrameEvidence(
            **{
                **sample_evidence().model_dump(),
                "captured_at": datetime(2026, 11, 5, 12, 0, 0),
            }
        )
