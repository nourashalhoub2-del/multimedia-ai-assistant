"""SessionStore contract: MemoryStore and PostgresSessionStore (opt-in PG)."""

from __future__ import annotations

import os
from uuid import uuid4

import pytest

from app.schemas.questions import QuestionResponse
from app.schemas.evidence import Uncertainty
from app.services.storage.memory_store import MemoryStore, SessionStore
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
from tests.integration.postgresql.conftest import pg_available, pg_conn, pg_migrated  # noqa: F401

SESSION_TTL = 3600


def _store_backends() -> list[str]:
    backends = ["memory"]
    if os.environ.get("TEST_DATABASE_URL", "").strip():
        backends.append("postgres")
    return backends


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "store_backend" in metafunc.fixturenames:
        metafunc.parametrize("store_backend", _store_backends())


@pytest.fixture
def store(store_backend: str, request: pytest.FixtureRequest) -> SessionStore:
    if store_backend == "memory":
        return MemoryStore()
    from app.db.psycopg_adapter import PsycopgSqlConnection
    from app.services.storage.postgres_session_store import PostgresSessionStore

    pg_conn = request.getfixturevalue("pg_conn")
    adapter = PsycopgSqlConnection(pg_conn)
    pg_store = PostgresSessionStore(adapter, max_frames_per_session=500)
    pg_store._pg_conn = pg_conn  # test helper only
    return pg_store


def _answer(session_id, answer_id, created_at, text: str = "A") -> QuestionResponse:
    return QuestionResponse(
        answer_id=answer_id,
        session_id=session_id,
        question_text="Q?",
        answer_text=text,
        language="en",
        uncertainty=Uncertainty(level="low", message="ok"),
        evidence_refs=[],
        created_at=created_at,
    )


def _ensure_sessions(store: SessionStore, *session_ids) -> None:
    if isinstance(store, MemoryStore):
        return
    from tests.integration.postgresql.conftest import insert_assistant_session

    conn = store._pg_conn  # type: ignore[attr-defined]
    for sid in session_ids:
        insert_assistant_session(conn, sid)
    conn.commit()


def test_session_isolation_for_frames(store: SessionStore) -> None:
    _ensure_sessions(store, SESSION_A, SESSION_B)
    store.add_frame(sample_evidence(session_id=SESSION_A, frame_id=FRAME_1))
    store.add_frame(sample_evidence(session_id=SESSION_B, frame_id=FRAME_2, ocr_text="OTHER"))
    a = store.list_frames(SESSION_A)
    b = store.list_frames(SESSION_B)
    assert len(a.frames) == 1 and len(b.frames) == 1
    assert a.frames[0].ocr_preview == ["EXIT"]
    assert b.frames[0].ocr_preview == ["OTHER"]


def test_frames_newest_first_and_pagination(store: SessionStore) -> None:
    _ensure_sessions(store, SESSION_A)
    store.add_frame(sample_evidence(frame_id=FRAME_1, captured_at=T0, ocr_text="OLD"))
    store.add_frame(sample_evidence(frame_id=FRAME_2, captured_at=T2, ocr_text="NEW"))
    store.add_frame(sample_evidence(frame_id=FRAME_3, captured_at=T1, ocr_text="MID"))
    page1 = store.list_frames(SESSION_A, limit=2)
    assert [f.frame_id for f in page1.frames] == [FRAME_2, FRAME_3]
    assert page1.next_cursor is not None
    page2 = store.list_frames(SESSION_A, limit=2, cursor=page1.next_cursor)
    assert len(page2.frames) == 1 and page2.frames[0].frame_id == FRAME_1


def test_duplicate_frame_id_is_idempotent(store: SessionStore) -> None:
    _ensure_sessions(store, SESSION_A)
    store.add_frame(sample_evidence(frame_id=FRAME_1))
    store.add_frame(sample_evidence(frame_id=FRAME_1, captured_at=T2))
    assert len(store.list_frames(SESSION_A).frames) == 1


def test_question_history_pagination(store: SessionStore) -> None:
    _ensure_sessions(store, SESSION_A)
    a1, a2, a3 = uuid4(), uuid4(), uuid4()
    store.add_question_answer(_answer(SESSION_A, a2, T2, "two"))
    store.add_question_answer(_answer(SESSION_A, a1, T0, "one"))
    store.add_question_answer(_answer(SESSION_A, a3, T1, "three"))
    page1 = store.list_history(SESSION_A, limit=2)
    assert [i.answer_id for i in page1.items] == [a2, a3]
    page2 = store.list_history(SESSION_A, limit=2, cursor=page1.next_cursor)
    assert page2.items[0].answer_id == a1


def test_delete_frames_scoped_to_session(store: SessionStore) -> None:
    _ensure_sessions(store, SESSION_A, SESSION_B)
    store.add_frame(sample_evidence(session_id=SESSION_A, frame_id=FRAME_1))
    store.add_frame(sample_evidence(session_id=SESSION_B, frame_id=FRAME_2))
    assert store.delete_frames(SESSION_A) == 1
    assert len(store.list_frames(SESSION_A).frames) == 0
    assert len(store.list_frames(SESSION_B).frames) == 1
