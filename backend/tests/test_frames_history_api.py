"""Integration tests for GET /frames and GET /history."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.services.storage.memory_store import MemoryStore
from tests.fixtures.evidence import (
    FRAME_1,
    FRAME_2,
    FRAME_3,
    SESSION_A,
    SESSION_B,
    T0,
    T1,
    T2,
    sample_evidence,
)


def test_list_frames_empty_session(client: TestClient) -> None:
    response = client.get(
        "/api/v1/frames",
        params={"session_id": str(SESSION_A)},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["session_id"] == str(SESSION_A)
    assert body["frames"] == []
    assert body["next_cursor"] is None


def test_list_frames_order_pagination_and_isolation(
    client: TestClient, memory_store: MemoryStore
) -> None:
    memory_store.add_frame(
        sample_evidence(frame_id=FRAME_1, captured_at=T0, ocr_text="OLD")
    )
    memory_store.add_frame(
        sample_evidence(frame_id=FRAME_2, captured_at=T2, ocr_text="NEW")
    )
    memory_store.add_frame(
        sample_evidence(frame_id=FRAME_3, captured_at=T1, ocr_text="MID")
    )
    memory_store.add_frame(
        sample_evidence(
            session_id=SESSION_B, frame_id=uuid4(), ocr_text="OTHER"
        )
    )

    page1 = client.get(
        "/api/v1/frames",
        params={"session_id": str(SESSION_A), "limit": 2},
    )
    assert page1.status_code == 200
    data1 = page1.json()
    assert [f["frame_id"] for f in data1["frames"]] == [str(FRAME_2), str(FRAME_3)]
    assert data1["next_cursor"] is not None

    page2 = client.get(
        "/api/v1/frames",
        params={
            "session_id": str(SESSION_A),
            "limit": 2,
            "cursor": data1["next_cursor"],
        },
    )
    assert page2.status_code == 200
    data2 = page2.json()
    assert len(data2["frames"]) == 1
    assert data2["frames"][0]["frame_id"] == str(FRAME_1)

    other = client.get(
        "/api/v1/frames",
        params={"session_id": str(SESSION_B)},
    )
    assert other.status_code == 200
    assert len(other.json()["frames"]) == 1
    assert other.json()["frames"][0]["ocr_preview"] == ["OTHER"]


def test_list_frames_invalid_cursor_returns_400(
    client: TestClient, memory_store: MemoryStore
) -> None:
    memory_store.add_frame(sample_evidence())
    response = client.get(
        "/api/v1/frames",
        params={"session_id": str(SESSION_A), "cursor": "not-a-valid-cursor"},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "app_error"


def test_history_after_question(client: TestClient, memory_store: MemoryStore) -> None:
    memory_store.add_frame(sample_evidence())
    post = client.post(
        "/api/v1/questions",
        json={
            "session_id": str(SESSION_A),
            "question_text": "What did the sign say?",
            "language": "en",
        },
    )
    assert post.status_code == 200
    answer_id = post.json()["answer_id"]

    history = client.get(
        "/api/v1/history",
        params={"session_id": str(SESSION_A)},
    )
    assert history.status_code == 200
    items = history.json()["items"]
    assert len(items) == 1
    assert items[0]["answer_id"] == answer_id
    assert items[0]["question_text"] == "What did the sign say?"
    assert items[0]["uncertainty"]["level"] in ("low", "medium", "high")
