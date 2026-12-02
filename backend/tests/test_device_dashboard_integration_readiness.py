"""Wave 10 — integration readiness probe and Tasks 31–32 contract smoke (in-process)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

_REPO = Path(__file__).resolve().parents[2]
_PROBE = _REPO / "scripts" / "integration_readiness_probe.py"


def test_integration_probe_script_runs_json() -> None:
    proc = subprocess.run(
        [sys.executable, str(_PROBE), "--json"],
        cwd=str(_REPO),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode in (0, 1), proc.stderr or proc.stdout
    data = json.loads(proc.stdout)
    names = {c["name"] for c in data["checks"]}
    assert "flutter_sdk" in names
    assert "livekit_preflight" in names
    assert data["device_dashboard_verified"] is False


def test_session_owner_frames_history_questions_round_trip(secure_client: TestClient, memory_store) -> None:
    """Task 31–32 HTTP contract: owner bearer only; session-bound reads/writes."""
    from tests.fixtures.evidence import sample_evidence
    from uuid import UUID, uuid4

    created = secure_client.post(
        "/api/v1/sessions",
        json={"consent": {"policy_version": "t", "camera": True}},
    )
    assert created.status_code in (200, 201)
    body = created.json()
    sid = body["session"]["session_id"]
    headers = {"Authorization": f"Bearer {body['credential']['access_token']}"}

    memory_store.add_frame(
        sample_evidence(session_id=UUID(sid), frame_id=uuid4(), ocr_text="EXIT")
    )

    frames = secure_client.get("/api/v1/frames", params={"session_id": sid}, headers=headers)
    assert frames.status_code == 200
    assert frames.json()["frames"]

    q = secure_client.post(
        "/api/v1/questions",
        json={"session_id": sid, "question_text": "What does the sign say?", "language": "en"},
        headers=headers,
    )
    assert q.status_code == 200
    assert q.json()["answer_text"]

    hist = secure_client.get("/api/v1/history", params={"session_id": sid}, headers=headers)
    assert hist.status_code == 200
    assert hist.json()["items"]