from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.api.deps import get_frame_ingestion_optional, get_semantic_search_rate_limiter
from app.schemas.evidence import BoundingBox, FrameEvidence, ObjectDetection, OcrLine
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from tests.test_session_auth import FULL_CONSENT, _auth, _create_session, _viewer_token


class FakeSemanticSearch:
    def __init__(self, session_id: UUID) -> None:
        self.session_id = session_id
        self.queries: list[tuple[UUID, str, int]] = []

    def search_by_meaning(self, session_id: UUID, text: str, *, limit: int):
        self.queries.append((session_id, text, limit))
        box = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.5, y_max=0.5)
        evidence = FrameEvidence(
            frame_id=uuid4(),
            session_id=self.session_id,
            captured_at=datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc),
            detections=[ObjectDetection(label="door", confidence=0.9, bbox=box)],
            ocr_lines=[OcrLine(text="EXIT", confidence=0.9, bbox=box)],
        )
        return [SimpleNamespace(evidence=evidence, similarity=0.82)]


def test_viewer_semantic_search_is_session_scoped_and_rate_limited(secure_client: TestClient) -> None:
    session_id, owner = _create_session(secure_client, FULL_CONSENT)
    other_id, other_owner = _create_session(secure_client, FULL_CONSENT)
    viewer = _viewer_token(secure_client, session_id, owner)
    other_viewer = _viewer_token(secure_client, other_id, other_owner)
    fake = FakeSemanticSearch(UUID(session_id))
    limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60)
    secure_client.app.dependency_overrides[get_frame_ingestion_optional] = lambda: fake
    secure_client.app.dependency_overrides[get_semantic_search_rate_limiter] = lambda: limiter
    path = f"/api/v1/sessions/{session_id}/semantic-search"

    denied = secure_client.post(path, headers=_auth(other_viewer), json={"text": "exit door"})
    assert denied.status_code == 403
    response = secure_client.post(path, headers=_auth(viewer), json={"text": "exit door", "limit": 5})
    assert response.status_code == 200
    assert response.json()["session_id"] == session_id
    assert response.json()["matches"][0] == {
        "observation_id": response.json()["matches"][0]["observation_id"],
        "captured_at": "2026-11-21T12:00:00Z",
        "objects": ["door"],
        "text": ["EXIT"],
        "similarity": 0.82,
    }
    assert fake.queries == [(UUID(session_id), "exit door", 5)]
    limited = secure_client.post(path, headers=_auth(viewer), json={"text": "door"})
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "60"
