"""Task 55 — Week 3 gate mock path (voice → retrieval → mock VLM → fake Piper).

REAL speech models, Piper binary, and LAN VLM are NOT used here.
"""

from __future__ import annotations

import base64
from uuid import UUID

import pytest

from tests.fixtures.evidence import sample_pipeline_evidence
from tests.test_voice_questions import post, start, voice, wav, validate_wav  # noqa: F401


@pytest.mark.usefixtures("voice")
def test_week3_mock_gate_voice_question_with_stored_evidence(voice, memory_store) -> None:
    client, stt, tts, runtime, _ = voice
    sid, auth = start(client)
    session_id = UUID(sid)
    memory_store.add_frame(sample_pipeline_evidence(session_id=session_id, ocr_text="EXIT"))
    stt.text = "What does the sign say?"
    stt.confidence = 0.92
    response = post(client, sid, auth)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transcript"] == "What does the sign say?"
    assert body["answer"]["language"] == "en"
    frames = client.get("/api/v1/frames", params={"session_id": sid}, headers=auth).json()["frames"]
    assert frames, "dashboard timeline needs at least one frame row"
    assert body["answer"]["evidence_refs"]
    assert body["answer"]["evidence_refs"][0]["frame_id"] in {f["frame_id"] for f in frames}
    assert body["answer"]["answer_text"]
    assert body["answer"]["uncertainty"]["level"] in ("low", "medium", "high")
    audio = base64.b64decode(body["speech"]["audio_base64"])
    assert validate_wav(audio).sample_rate == 22050
    history = client.get("/api/v1/history", params={"session_id": sid}, headers=auth).json()["items"]
    assert history and history[0]["question_text"] == "What does the sign say?"
    assert len(tts.spoken) >= 1  # fake TTS invoked when speak=true (default)
