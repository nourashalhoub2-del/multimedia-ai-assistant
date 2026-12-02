"""Tasks 33–35 / 54 — speech degradation and language policy (mock providers only)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.test_voice_questions import post, start, voice  # noqa: F401


def test_arabic_text_question_rejected_on_mock_vlm(secure_client: TestClient) -> None:
    created = secure_client.post(
        "/api/v1/sessions",
        json={"consent": {"policy_version": "v1", "camera": True, "microphone": True}},
    ).json()
    sid, token = created["session"]["session_id"], created["credential"]["access_token"]
    r = secure_client.post(
        "/api/v1/questions",
        json={"session_id": sid, "question_text": "ما هذا؟", "language": "ar"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 422
    assert r.json()["error"] == "unsupported_language"


@pytest.mark.usefixtures("voice")
def test_stt_unavailable_returns_503(voice, monkeypatch) -> None:
    client, _, _, runtime, _ = voice
    sid, auth = start(client)

    class EmptyStt:
        name = "none"
        languages = frozenset()

    runtime.providers = lambda: (None, runtime.tts)  # type: ignore[method-assign]

    r = post(client, sid, auth)
    assert r.status_code == 503
    assert r.json()["error"] == "stt_unavailable"


def test_english_voice_question_succeeds_with_fake_stt(voice) -> None:  # noqa: F811
    client, _, _, _, _ = voice
    sid, auth = start(client)
    assert post(client, sid, auth).status_code == 200


@pytest.mark.usefixtures("voice")
def test_arabic_stt_with_default_english_answer_succeeds(voice) -> None:
    client, stt, _, _, _ = voice
    sid, auth = start(client)
    # Arabic speech (an English transcript in Arabic mode is refused since round 2).
    stt.text = "ما هذا؟"
    r = post(client, sid, auth, language="ar")
    assert r.status_code == 200
    assert r.json()["answer"]["language"] == "en"


@pytest.mark.usefixtures("voice")
def test_arabic_answer_language_rejected_on_voice(voice) -> None:
    client, stt, _, _, _ = voice
    sid, auth = start(client)
    assert post(client, sid, auth, language="en", answer_language="ar").status_code == 422
