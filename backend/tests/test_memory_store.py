"""MemoryStore tests — ordering, pagination, session isolation."""

from uuid import uuid4

import pytest

from app.schemas.questions import QuestionResponse
from app.schemas.evidence import Uncertainty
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


def test_session_isolation_for_frames() -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence(session_id=SESSION_A, frame_id=FRAME_1))
    store.add_frame(
        sample_evidence(session_id=SESSION_B, frame_id=FRAME_2, ocr_text="OTHER")
    )
    a = store.list_frames(SESSION_A)
    b = store.list_frames(SESSION_B)
    assert len(a.frames) == 1
    assert len(b.frames) == 1
    assert a.frames[0].ocr_preview == ["EXIT"]
    assert b.frames[0].ocr_preview == ["OTHER"]


def test_frames_newest_first_and_pagination() -> None:
    store = MemoryStore()
    store.add_frame(
        sample_evidence(frame_id=FRAME_1, captured_at=T0, ocr_text="OLD")
    )
    store.add_frame(
        sample_evidence(frame_id=FRAME_2, captured_at=T2, ocr_text="NEW")
    )
    store.add_frame(
        sample_evidence(frame_id=FRAME_3, captured_at=T1, ocr_text="MID")
    )

    page1 = store.list_frames(SESSION_A, limit=2)
    assert [f.frame_id for f in page1.frames] == [FRAME_2, FRAME_3]
    assert page1.next_cursor is not None

    page2 = store.list_frames(SESSION_A, limit=2, cursor=page1.next_cursor)
    assert len(page2.frames) == 1
    assert page2.frames[0].frame_id == FRAME_1
    assert page2.next_cursor is None


def test_duplicate_frame_id_is_idempotent() -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence(frame_id=FRAME_1))
    store.add_frame(sample_evidence(frame_id=FRAME_1, captured_at=T2))
    listed = store.list_frames(SESSION_A)
    assert len(listed.frames) == 1 and listed.frames[0].frame_id == FRAME_1


def test_list_recent_frame_evidence_respects_session_and_limit() -> None:
    store = MemoryStore()
    store.add_frame(
        sample_evidence(frame_id=FRAME_1, captured_at=T0, ocr_text="OLD")
    )
    store.add_frame(
        sample_evidence(frame_id=FRAME_2, captured_at=T2, ocr_text="NEW")
    )
    store.add_frame(
        sample_evidence(
            session_id=SESSION_B, frame_id=FRAME_3, captured_at=T1, ocr_text="OTHER"
        )
    )
    recent = store.list_recent_frame_evidence(SESSION_A, limit=1)
    assert len(recent) == 1
    assert recent[0].frame_id == FRAME_2
    assert recent[0].ocr_lines[0].text == "NEW"
    assert store.list_recent_frame_evidence(SESSION_B, limit=10)[0].ocr_lines[
        0
    ].text == "OTHER"


def test_frames_pagination_same_timestamp_tiebreak() -> None:
    store = MemoryStore()
    store.add_frame(
        sample_evidence(frame_id=FRAME_1, captured_at=T1, ocr_text="A")
    )
    store.add_frame(
        sample_evidence(frame_id=FRAME_2, captured_at=T1, ocr_text="B")
    )
    page1 = store.list_frames(SESSION_A, limit=1)
    assert len(page1.frames) == 1
    assert page1.next_cursor is not None
    page2 = store.list_frames(SESSION_A, limit=1, cursor=page1.next_cursor)
    assert len(page2.frames) == 1
    assert page1.frames[0].frame_id != page2.frames[0].frame_id
    ids = {page1.frames[0].frame_id, page2.frames[0].frame_id}
    assert ids == {FRAME_1, FRAME_2}


def test_history_pagination_deterministic() -> None:
    store = MemoryStore()
    a1 = uuid4()
    a2 = uuid4()
    a3 = uuid4()
    store.add_question_answer(_answer(SESSION_A, a2, T2, "two"))
    store.add_question_answer(_answer(SESSION_A, a1, T0, "one"))
    store.add_question_answer(_answer(SESSION_A, a3, T1, "three"))

    page1 = store.list_history(SESSION_A, limit=2)
    assert [i.answer_id for i in page1.items] == [a2, a3]
    page2 = store.list_history(SESSION_A, limit=2, cursor=page1.next_cursor)
    assert len(page2.items) == 1
    assert page2.items[0].answer_id == a1
