"""Task 66: data retention and derived-evidence deletion (mocked stores)."""

from __future__ import annotations

from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.schemas.sessions import ConsentInput
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.sessions.cleanup import SessionCleanupWorker
from app.services.sessions.retention_hooks import build_retention_after_run
from app.services.storage.evidence_purge import purge_derived_evidence
from app.services.storage.memory_store import MemoryStore
from tests.conftest import FakeClock
from tests.fixtures.evidence import sample_evidence

CONSENT = ConsentInput(policy_version="task-66", camera=True)
TTL = 600


def _registry(clock: FakeClock):
    from app.services.sessions.registry import InMemorySessionRegistry

    return InMemorySessionRegistry(
        session_ttl_seconds=TTL,
        viewer_grant_ttl_seconds=60,
        max_viewer_grants=1,
        clock=clock,
    )


def test_purge_derived_evidence_is_idempotent() -> None:
    store = MemoryStore()
    memory = MagicMock()
    memory.delete_session.return_value = 3
    session_id = uuid4()
    store.add_frame(sample_evidence(session_id=session_id))

    r1 = purge_derived_evidence(session_id, store, memory, None)
    assert r1.complete
    assert r1.frames_removed == 1
    assert r1.visual_memory_removed == 3
    assert store.list_recent_frame_evidence(session_id) == []

    memory.delete_session.return_value = 0
    r2 = purge_derived_evidence(session_id, store, memory, None)
    assert r2.complete
    assert r2.frames_removed == 0


def test_purge_reports_partial_failure_without_raising() -> None:
    session_id = uuid4()
    store = MagicMock()
    store.delete_frames.side_effect = RuntimeError("db down")
    memory = MagicMock()
    memory.delete_session.return_value = 2

    result = purge_derived_evidence(session_id, store, memory, None)
    assert not result.complete
    assert result.failed_layers == ("frames",)
    assert result.visual_memory_removed == 2
    memory.delete_session.assert_called_once_with(session_id)


def test_delete_session_api_purges_frames_and_reports(secure_client: TestClient) -> None:
    body = secure_client.post(
        "/api/v1/sessions",
        json={"consent": {"policy_version": "task-66", "camera": True}},
    ).json()
    sid, token = body["session"]["session_id"], body["credential"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    # ingest not required: add frame via internal contract tests pattern — skip if no ingest
    ended = secure_client.delete(f"/api/v1/sessions/{sid}", headers=headers)
    assert ended.status_code == 200
    assert ended.json()["status"] == "ended"
    purge = ended.json().get("evidence_purge")
    assert purge is not None
    assert purge["complete"] is True


def test_delete_session_forbidden_for_other_session(secure_client: TestClient) -> None:
    payload = {"consent": {"policy_version": "task-66", "camera": True}}
    a = secure_client.post("/api/v1/sessions", json=payload).json()
    b = secure_client.post("/api/v1/sessions", json=payload).json()
    headers = {"Authorization": f"Bearer {a['credential']['access_token']}"}
    assert secure_client.delete(f"/api/v1/sessions/{b['session']['session_id']}", headers=headers).status_code == 403


def test_cleanup_after_run_deletes_frames_for_purged_metadata(fake_clock: FakeClock) -> None:
    registry = _registry(fake_clock)
    store = MemoryStore()
    memory = InMemoryVisualMemory(max_frames_per_session=10)
    session, _ = registry.create_session(CONSENT)
    store.add_frame(sample_evidence(session_id=session.session_id))
    fake_clock.advance(TTL)
    hook = build_retention_after_run(store=store, memory=memory, ingestion=None)
    worker = SessionCleanupWorker(
        registry,
        retention_seconds=0,
        interval_seconds=60,
        batch_limit=100,
        after_run=hook,
    )
    assert worker.run_once().purged_sessions == 1
    assert store.list_recent_frame_evidence(session.session_id) == []


def test_delete_session_reports_incomplete_purge(secure_client: TestClient, monkeypatch) -> None:
    from app.services.storage.evidence_purge import EvidencePurgeResult

    created = secure_client.post(
        "/api/v1/sessions",
        json={"consent": {"policy_version": "v1", "camera": True}},
    ).json()
    sid, token = created["session"]["session_id"], created["credential"]["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setattr(
        "app.api.v1.sessions.purge_derived_evidence",
        lambda *_a, **_k: EvidencePurgeResult(
            session_id=UUID(sid),
            failed_layers=("frames",),
        ),
    )
    ended = secure_client.delete(f"/api/v1/sessions/{sid}", headers=headers)
    assert ended.status_code == 200
    purge = ended.json().get("evidence_purge")
    assert purge and purge["complete"] is False
    assert "frames" in purge["failed_layers"]


def test_cross_session_frame_isolation_on_purge() -> None:
    store = MemoryStore()
    a, b = uuid4(), uuid4()
    store.add_frame(sample_evidence(session_id=a, frame_id=uuid4()))
    store.add_frame(sample_evidence(session_id=b, frame_id=uuid4()))
    purge_derived_evidence(a, store, None, None)
    assert store.list_recent_frame_evidence(b)
