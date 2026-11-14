"""Task 54 wave 3 — text/voice answer language parity (mock + grounded; no real models)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from tests.test_voice_questions import post, start, voice  # noqa: F401


def _session(client: TestClient, *, mic: bool = False) -> tuple[str, dict[str, str]]:
    body = client.post(
        "/api/v1/sessions",
        json={"consent": {"policy_version": "v1", "camera": True, "microphone": mic}},
    ).json()
    sid = body["session"]["session_id"]
    return sid, {"Authorization": f"Bearer {body['credential']['access_token']}"}


def test_english_text_question_succeeds_on_mock(secure_client: TestClient) -> None:
    sid, auth = _session(secure_client)
    r = secure_client.post(
        "/api/v1/questions",
        json={"session_id": sid, "question_text": "What is ahead?", "language": "en"},
        headers=auth,
    )
    assert r.status_code == 200
    assert r.json()["language"] == "en"


@pytest.mark.parametrize("provider", ["mock", "grounded"])
def test_arabic_text_rejected_until_certified(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    monkeypatch.setenv("VLM_PROVIDER", provider)
    get_settings.cache_clear()
    try:
        sid, auth = _session(secure_client)
        r = secure_client.post(
            "/api/v1/questions",
            json={"session_id": sid, "question_text": "ما هذا؟", "language": "ar"},
            headers=auth,
        )
        assert r.status_code == 422
        body = r.json()
        assert body["error"] == "unsupported_language"
        assert "not certified" in body["message"].lower()
    finally:
        get_settings.cache_clear()


@pytest.mark.usefixtures("voice")
def test_arabic_stt_english_answer_voice_path(voice) -> None:
    client, stt, tts, _, _ = voice
    sid, auth = start(client)
    stt.text = "ما هذا؟"
    r = post(client, sid, auth, language="ar", answer_language="en")
    assert r.status_code == 200
    assert r.json()["answer"]["language"] == "en"
    assert tts.spoken


@pytest.mark.usefixtures("voice")
def test_arabic_answer_language_rejected_on_voice_matches_text(voice) -> None:
    client, stt, tts, _, _ = voice
    sid, auth = start(client)
    r = post(client, sid, auth, language="en", answer_language="ar")
    assert r.status_code == 422
    assert r.json()["error"] == "unsupported_language"
    assert tts.spoken == []


def test_arabic_allowed_only_with_explicit_certification_flag(
    secure_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VLM_PROVIDER", "grounded")
    monkeypatch.setenv("ARABIC_ANSWER_CERTIFIED", "true")
    get_settings.cache_clear()
    try:
        caps = secure_client.get("/api/v1/capabilities").json()
        assert "ar" in caps["answer_languages"]
        assert caps["answer_language_certification"]["ar"] == "certified"
    finally:
        monkeypatch.delenv("ARABIC_ANSWER_CERTIFIED", raising=False)
        get_settings.cache_clear()


def test_capabilities_fail_closed_on_missing_certification_map(secure_client: TestClient) -> None:
    body = secure_client.get("/api/v1/capabilities").json()
    assert "answer_language_certification" in body
    assert body["answer_languages"] == ["en"]
    assert "not_certified" in body["answer_language_certification"]["ar"] or "draft" in body[
        "answer_language_certification"
    ]["ar"]


@pytest.mark.usefixtures("voice")
def test_stt_ready_does_not_imply_arabic_answer_certified(voice) -> None:
    client, _, _, _, _ = voice
    caps = client.get("/api/v1/capabilities").json()
    assert caps["speech_to_text"]["state"] == "ready"
    assert caps["answer_languages"] == ["en"]
    assert "not_certified" in caps["answer_language_certification"]["ar"] or caps[
        "answer_language_certification"
    ]["ar"].startswith("draft")


def test_piper_arabic_block_separate_from_answer_certification(secure_client: TestClient) -> None:
    caps = secure_client.get("/api/v1/capabilities").json()
    tts_ar = caps.get("text_to_speech_arabic")
    if tts_ar is not None:
        assert tts_ar.get("demo_status") != "certified" or not caps["answer_language_certification"].get(
            "ar", ""
        ).startswith("certified")
