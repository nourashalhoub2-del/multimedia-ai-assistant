"""Task 36 — wire POST /questions to vision-pipeline evidence (MockVlm default).

Real: HTTP auth, consent, Pillow decode, ingestion → SessionStore, question
orchestration. Fake: detector/OCR engines (no neural models). These tests prove
integration and honesty (uncertainty, session scope, capability disclosure);
they are NOT evidence of YOLO/OCR/VLM quality on real scenes.
"""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from tests.test_frame_ingestion_api import (  # noqa: F401
    detector,
    frame_client,
    ingestion,
    monotonic,
    send,
    start,
)


def _ask(client: TestClient, session_id: str, token: str, question: str) -> dict:
    r = client.post(
        "/api/v1/questions",
        json={"session_id": session_id, "question_text": question, "language": "en"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_ingest_then_mock_vlm_answers_from_stored_pipeline_evidence(
    frame_client: TestClient, fake_clock, memory_store
) -> None:
    sid, token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200

    body = _ask(frame_client, sid, token, "What did the sign say?")
    assert "EXIT" in body["answer_text"]
    assert body["uncertainty"]["level"] in ("low", "medium")
    assert body["evidence_refs"]
    assert body["evidence_refs"][0]["ocr_snippets"] == ["EXIT"]
    assert body["evidence_refs"][0]["detection_labels"] == ["door"]

    stored = memory_store.list_recent_frame_evidence(UUID(sid))
    assert stored and stored[0].provenance.detection.provider.startswith("fake")


def test_question_without_ingested_frames_reports_high_uncertainty(
    frame_client: TestClient,
) -> None:
    sid, token = start(frame_client)
    body = _ask(frame_client, sid, token, "What did the sign say?")
    assert body["uncertainty"]["level"] == "high"
    assert body["evidence_refs"] == []
    assert "not sure" in body["answer_text"].lower() or "did not" in body["answer_text"].lower()


def test_ingested_evidence_is_isolated_per_session(
    frame_client: TestClient, fake_clock
) -> None:
    sid_a, token_a = start(frame_client)
    assert send(frame_client, sid_a, token_a, fake_clock=fake_clock).status_code == 200

    _sid_b, token_b = start(frame_client)
    body_b = _ask(frame_client, _sid_b, token_b, "What did the sign say?")
    assert body_b["uncertainty"]["level"] == "high"
    assert "EXIT" not in body_b["answer_text"]


def test_capabilities_discloses_mock_vlm_separate_from_vision_runtime(
    frame_client: TestClient,
) -> None:
    caps = frame_client.get("/api/v1/capabilities").json()
    assert caps["answer_provider"] == "mock"
    assert caps["frame_ingestion_enabled"] is True
    assert caps["answer_provider"] not in ("local_smol", "local_llm")
    # Vision component states describe configuration/runtime loading, not VLM identity.
    for key in ("object_detection", "ocr"):
        assert caps[key]["state"] in ("not_configured", "not_loaded", "ready", "unavailable")


def test_other_session_token_cannot_ask_about_ingested_session(
    frame_client: TestClient, fake_clock
) -> None:
    sid, token = start(frame_client)
    _other_sid, other_token = start(frame_client)
    assert send(frame_client, sid, token, fake_clock=fake_clock).status_code == 200

    r = frame_client.post(
        "/api/v1/questions",
        json={"session_id": sid, "question_text": "What did the sign say?", "language": "en"},
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert r.status_code == 403
