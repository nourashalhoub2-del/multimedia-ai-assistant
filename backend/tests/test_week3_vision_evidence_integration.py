"""Tasks 55/36/48 — grounded evidence refs, session isolation, honest degradation (mock path).

Uses Fake STT/TTS and ``VLM_PROVIDER=grounded`` only — not real Piper/VLM.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from tests.fixtures.evidence import sample_evidence, sample_pipeline_evidence
from tests.test_voice_questions import post, start, voice  # noqa: F401


@pytest.mark.usefixtures("voice")
def test_voice_answer_cites_stored_frames_with_resolvable_refs(voice, memory_store) -> None:
    client, stt, _, _, _ = voice
    sid, auth = start(client)
    session_id = UUID(sid)
    memory_store.add_frame(sample_pipeline_evidence(session_id=session_id))
    stt.text = "What does the sign say?"
    r = post(client, sid, auth)
    assert r.status_code == 200, r.text
    answer = r.json()["answer"]
    refs = answer["evidence_refs"]
    assert refs, "grounded path must cite stored frames when evidence is fresh"
    frames = client.get("/api/v1/frames", params={"session_id": sid}, headers=auth).json()["frames"]
    stored_ids = {f["frame_id"] for f in frames}
    for ref in refs:
        assert ref["frame_id"] in stored_ids
    assert any("EXIT" in (ref.get("ocr_snippets") or []) for ref in refs)


@pytest.mark.usefixtures("voice")
def test_voice_cross_session_does_not_leak_evidence_refs(voice, memory_store) -> None:
    client, stt, _, _, _ = voice
    sid_a, _auth_a = start(client)
    memory_store.add_frame(sample_pipeline_evidence(session_id=UUID(sid_a)))
    sid_b, auth_b = start(client)
    stt.text = "What does the sign say?"
    r = post(client, sid_b, auth_b)
    assert r.status_code == 200, r.text
    answer = r.json()["answer"]
    assert answer["uncertainty"]["level"] == "high"
    assert answer["evidence_refs"] == []
    assert "EXIT" not in answer["answer_text"]


@pytest.mark.usefixtures("voice")
def test_voice_without_evidence_high_uncertainty_no_fabrication(voice) -> None:
    client, stt, _, _, _ = voice
    sid, auth = start(client)
    stt.text = "What color is the wall?"
    r = post(client, sid, auth)
    body = r.json()
    assert body["answer"]["uncertainty"]["level"] == "high"
    assert body["answer"]["evidence_refs"] == []
    text = body["answer"]["answer_text"].lower()
    assert body["answer"]["uncertainty"]["reason_code"] in ("no_evidence", None) or any(
        phrase in text
        for phrase in ("not enough", "did not", "not sure", "don't have any", "can't answer", "observations")
    )


@pytest.mark.usefixtures("voice")
def test_stale_evidence_not_cited_as_fresh_refs(voice, memory_store) -> None:
    client, stt, _, _, _ = voice
    sid, auth = start(client)
    stale_at = datetime.now(timezone.utc) - timedelta(hours=2)
    memory_store.add_frame(
        sample_evidence(session_id=UUID(sid), captured_at=stale_at, ocr_text="STALE-SIGN")
    )
    stt.text = "What does the sign say?"
    r = post(client, sid, auth)
    assert r.status_code == 200, r.text
    answer = r.json()["answer"]
    assert "STALE-SIGN" not in answer["answer_text"]
    for ref in answer.get("evidence_refs") or []:
        assert ref.get("frame_id") is not None


@pytest.mark.usefixtures("voice")
def test_evidence_refs_frame_ids_belong_to_requesting_session(voice, memory_store) -> None:
    client, stt, _, _, _ = voice
    sid, auth = start(client)
    memory_store.add_frame(sample_pipeline_evidence(session_id=UUID(sid)))
    stt.text = "What does the sign say?"
    refs = post(client, sid, auth).json()["answer"]["evidence_refs"]
    frames = client.get("/api/v1/frames", params={"session_id": sid}, headers=auth).json()["frames"]
    owned = {f["frame_id"] for f in frames}
    for ref in refs:
        assert ref["frame_id"] in owned
