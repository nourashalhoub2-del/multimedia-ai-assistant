"""Task 66 — ending/deleting a session removes its derived evidence (in-memory backends).

End-to-end over HTTP with the real ``MemoryStore`` and ``InMemoryVisualMemory``:
frames, visual-memory observations (labels, OCR text) and CLIP embeddings of the
deleted session are gone; another session's data is untouched.

Q&A history is RETAINED by agreed decision D9 (docs/api-additions-2026-11.md,
docs/frame-ingestion-contract.md); this test pins that behaviour so changing it
is a deliberate team decision, not an accident.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_visual_memory_optional
from app.schemas.evidence import AnalysisRun, EvidenceProvenance
from app.schemas.questions import QuestionResponse
from app.schemas.evidence import Uncertainty
from app.schemas.sessions import ConsentRecord
from app.services.memory.query import ObservationQuery
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.storage.memory_store import MemoryStore
from tests.fixtures.evidence import sample_evidence
from tests.test_session_auth import _auth, _create_session

_VECTOR = [0.5, 0.5, 0.5, 0.5]


def _evidence(session_id: UUID, *, minutes_ago: float):
    now = datetime.now(timezone.utc)
    ev = sample_evidence(frame_id=uuid4(), session_id=session_id, captured_at=now - timedelta(minutes=minutes_ago))
    return ev.model_copy(update={
        "clip_embedding": list(_VECTOR),
        "clip_embedding_id": str(ev.frame_id),
        "provenance": EvidenceProvenance(
            pipeline_version="test",
            processed_width=64,
            processed_height=48,
            detection=AnalysisRun(provider="fake", status="ok"),
            ocr=AnalysisRun(provider="fake", status="ok"),
            embedding=AnalysisRun(provider="fake-emb", status="ok"),
        ),
    })


def _seed(session_id: UUID, store: MemoryStore, memory: InMemoryVisualMemory, *, frames: int = 3) -> None:
    now = datetime.now(timezone.utc)
    consent = ConsentRecord(policy_version="t", camera=True, recorded_at=now)
    for i in range(frames):
        ev = _evidence(session_id, minutes_ago=i + 1)
        store.add_frame(ev)
        memory.record(ev, consent=consent, session_active=True, retention=timedelta(hours=1), now=now)
    store.add_question_answer(
        QuestionResponse(
            answer_id=uuid4(), session_id=session_id, question_text="What does the sign say?",
            answer_text="The text reads: EXIT.", language="en",
            uncertainty=Uncertainty(level="low", message="test"), evidence_refs=[], created_at=now,
        )
    )


@pytest.fixture
def visual_memory(secure_client: TestClient):
    memory = InMemoryVisualMemory()
    secure_client.app.dependency_overrides[get_visual_memory_optional] = lambda: memory
    yield memory
    secure_client.app.dependency_overrides.pop(get_visual_memory_optional, None)


def _counts(session_id: UUID, store: MemoryStore, memory: InMemoryVisualMemory) -> dict[str, int]:
    return {
        "frames": len(store.list_recent_frame_evidence(session_id, limit=100)),
        "observations": len(memory.query(session_id, ObservationQuery(limit=100)).observations),
        "label_hits": len(memory.search(session_id, "door")),
        "text_hits": len(memory.search(session_id, "EXIT")),
        "embeddings": len(memory.search_similar(session_id, list(_VECTOR), limit=100)),
        "history": len(store.list_history(session_id, limit=100).items),
    }


@pytest.mark.parametrize("action", ["DELETE", "END"])
def test_session_removal_purges_frames_observations_and_embeddings(
    secure_client: TestClient, memory_store: MemoryStore, visual_memory: InMemoryVisualMemory, action: str
) -> None:
    sid_a, token_a = _create_session(secure_client)
    sid_b, token_b = _create_session(secure_client)
    a, b = UUID(sid_a), UUID(sid_b)
    _seed(a, memory_store, visual_memory)
    _seed(b, memory_store, visual_memory)
    before_b = _counts(b, memory_store, visual_memory)
    assert _counts(a, memory_store, visual_memory) == before_b == {
        "frames": 3, "observations": 3, "label_hits": 3, "text_hits": 3, "embeddings": 3, "history": 1,
    }

    if action == "DELETE":
        resp = secure_client.delete(f"/api/v1/sessions/{sid_a}", headers=_auth(token_a))
    else:
        resp = secure_client.post(f"/api/v1/sessions/{sid_a}/end", headers=_auth(token_a))
    assert resp.status_code == 200, resp.text
    report = resp.json()["evidence_purge"]
    assert report["complete"] is True
    assert report["frames_removed"] == 3
    assert report["visual_memory_removed"] == 3

    after_a = _counts(a, memory_store, visual_memory)
    assert after_a == {
        "frames": 0, "observations": 0, "label_hits": 0, "text_hits": 0, "embeddings": 0,
        "history": 1,  # D9: Q&A history retained by agreed decision
    }
    # The other session is untouched.
    assert _counts(b, memory_store, visual_memory) == before_b
    assert secure_client.get(f"/api/v1/sessions/{sid_b}", headers=_auth(token_b)).json()["status"] == "active"


def test_repeat_delete_is_rejected_and_data_stays_gone(
    secure_client: TestClient, memory_store: MemoryStore, visual_memory: InMemoryVisualMemory
) -> None:
    sid, token = _create_session(secure_client)
    _seed(UUID(sid), memory_store, visual_memory)
    first = secure_client.delete(f"/api/v1/sessions/{sid}", headers=_auth(token))
    assert first.status_code == 200
    second = secure_client.delete(f"/api/v1/sessions/{sid}", headers=_auth(token))
    # Ending the session revokes its credential: a repeat delete is unauthenticated.
    assert second.status_code == 401
    assert _counts(UUID(sid), memory_store, visual_memory)["frames"] == 0


def test_purge_report_contains_counts_only(
    secure_client: TestClient, memory_store: MemoryStore, visual_memory: InMemoryVisualMemory
) -> None:
    """Audit-safe: the purge report carries counts, never content or identifiers of frames."""
    sid, token = _create_session(secure_client)
    _seed(UUID(sid), memory_store, visual_memory)
    report = secure_client.delete(f"/api/v1/sessions/{sid}", headers=_auth(token)).json()["evidence_purge"]
    assert set(report) == {"complete", "ingestion_removed", "frames_removed", "visual_memory_removed", "failed_layers"}
    flat = str(report)
    assert "EXIT" not in flat and "door" not in flat
