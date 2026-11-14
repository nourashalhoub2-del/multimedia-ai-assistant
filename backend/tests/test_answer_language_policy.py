"""Task 54 — answer language certification policy (mock VLM vs grounded)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.questions.answer_language_policy import (
    CERTIFIED,
    DRAFT_PROVIDER,
    NOT_CERTIFIED_AR,
    answer_language_certification,
    supported_answer_languages,
)
def test_mock_vlm_certifies_only_english() -> None:
    from app.config import Settings

    settings = Settings(_env_file=None, VLM_PROVIDER="mock")
    assert supported_answer_languages(settings) == frozenset({"en"})
    assert answer_language_certification(settings) == {"en": CERTIFIED, "ar": NOT_CERTIFIED_AR}


def test_local_llm_draft_does_not_certify_arabic_answers() -> None:
    from app.config import Settings
    from app.services.questions.answer_language_policy import provider_draft_answer_languages

    settings = Settings(
        _env_file=None,
        VLM_PROVIDER="local_llm",
        LOCAL_LLM_URL="http://127.0.0.1:11434",
        LOCAL_LLM_MODEL="m",
    )
    assert "ar" in provider_draft_answer_languages(settings)
    assert supported_answer_languages(settings) == frozenset({"en"})


def test_grounded_shows_arabic_draft_but_generation_is_english_only() -> None:
    from app.config import Settings
    from app.services.questions.answer_language_policy import provider_draft_answer_languages

    settings = Settings(_env_file=None, VLM_PROVIDER="grounded")
    assert supported_answer_languages(settings) == frozenset({"en"})
    assert "ar" in provider_draft_answer_languages(settings)
    assert answer_language_certification(settings)["ar"] == DRAFT_PROVIDER


def test_capabilities_exposes_certification_separate_from_languages(
    secure_client: TestClient,
) -> None:
    body = secure_client.get("/api/v1/capabilities").json()
    assert body["answer_languages"] == ["en"]
    assert body["answer_language_certification"]["en"] == CERTIFIED
    assert "not_certified" in body["answer_language_certification"]["ar"]
    assert body.get("text_to_speech_arabic") is None or isinstance(body["text_to_speech_arabic"], dict)


def test_arabic_question_on_mock_returns_422_not_certified(
    secure_client: TestClient,
) -> None:
    created = secure_client.post(
        "/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}}
    ).json()
    sid = created["session"]["session_id"]
    token = created["credential"]["access_token"]
    response = secure_client.post(
        "/api/v1/questions",
        json={"session_id": sid, "question_text": "ما هذا؟", "language": "ar"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422
    assert response.json()["error"] == "unsupported_language"
    assert "not certified" in response.json()["message"].lower()
