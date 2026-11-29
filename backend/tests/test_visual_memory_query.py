"""Full-session visual-memory search: filters, ordering, stable pagination, isolation.

Runs every scenario against BOTH stores. The PostgreSQL store talks to a
row-storing fake that interprets QUERY_DESC/QUERY_ASC parameters BY POSITION,
so a wrong parameter order fails these tests. It does not prove the SQL runs on
a real PostgreSQL server (no database is installed).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.services.memory.query import InvalidCursor, InvalidQuery, ObservationQuery, encode_cursor
from app.services.memory.visual_memory import QUERY_ASC, QUERY_DESC, InMemoryVisualMemory, PostgresVisualMemory
from tests.test_visual_memory_recent import NOW, RowStore, consent, evidence


class QueryRowStore(RowStore):
    def execute(self, sql, params=()):
        if sql not in (QUERY_DESC, QUERY_ASC):
            return super().execute(sql, params)
        self.reads.append((sql, params))
        (image_cutoff, image_now, sid, since, until, now, cutoff, labels, sid2, labels2,
         text, sid3, like, has_text, sid4, after_t, after_id, limit) = params
        assert sid == sid2 == sid3 == sid4 and labels == labels2
        rows = []
        for o in self.obs.values():
            if o[1] != sid or not (since <= o[2] < until) or o[4] <= now or o[2] <= cutoff:
                continue
            oid = o[0]
            if has_text and not any(t[1] == oid and t[2] == sid and t[3].strip() for t in self.ocr):
                continue
            if labels is not None and not any(d[1] == oid and d[2] == sid and d[3] in labels for d in self.dets):
                continue
            if text is not None:
                needle = like[1:-1].replace("\\%", "%").replace("\\_", "_").replace("\\\\", "\\").casefold()
                if not any(t[1] == oid and t[2] == sid and needle in t[3].casefold() for t in self.ocr):
                    continue
            key, after = (o[2], str(oid)), (after_t, str(after_id))
            if (sql == QUERY_DESC and key < after) or (sql == QUERY_ASC and key > after):
                rows.append(o)
        rows.sort(key=lambda o: (o[2], str(o[0])), reverse=sql == QUERY_DESC)
        return [(o[0], o[2], o[5], o[6], o[7], o[8], o[9]) for o in rows[:limit]]


STORES = [lambda: PostgresVisualMemory(QueryRowStore(), clock=lambda: NOW), lambda: InMemoryVisualMemory(max_frames_per_session=1000)]


def put(memory, ev):
    memory.record(ev, consent=consent(), session_active=True, retention=timedelta(hours=6), now=NOW)


def collect(memory, sid, **kw) -> list:
    out, cursor = [], None
    for _ in range(100):
        page = memory.query(sid, ObservationQuery(cursor=cursor, **kw))
        out.extend(page.observations)
        if page.next_cursor is None:
            return out
        cursor = page.next_cursor
    raise AssertionError("pagination did not terminate")


@pytest.fixture(params=STORES, ids=["postgres-fake", "in-memory"])
def memory(request):
    return request.param()


def test_finds_matches_far_beyond_the_recent_window(memory) -> None:
    sid = uuid4()
    for minute in range(300):
        put(memory, evidence(sid, minute, labels=("chair",), texts=()))
    target = evidence(sid, 250, labels=("dog",), texts=("PHARMACY",))
    put(memory, target)
    page = memory.query(sid, ObservationQuery(labels=("dog",)))
    assert [e.frame_id for e in page.observations] == [target.frame_id]
    assert memory.query(sid, ObservationQuery(text="pharm")).observations[0].frame_id == target.frame_id
    assert memory.query(sid, ObservationQuery(labels=("giraffe",))).observations == []


def test_pagination_is_complete_and_stable_with_identical_timestamps(memory) -> None:
    sid = uuid4()
    same = [evidence(sid, 5) for _ in range(7)]
    others = [evidence(sid, m) for m in (1, 2, 9)]
    for ev in same + others:
        put(memory, ev)
    desc = collect(memory, sid, limit=3)
    asc = collect(memory, sid, limit=4, order="asc")
    assert len(desc) == 10 and len({e.frame_id for e in desc}) == 10
    assert [e.frame_id for e in asc] == [e.frame_id for e in reversed(desc)]
    times = [e.captured_at for e in desc]
    assert times == sorted(times, reverse=True)


def test_multiple_labels_text_and_time_boundaries(memory) -> None:
    sid = uuid4()
    a = evidence(sid, 10, labels=("door",), texts=("EXIT",))
    b = evidence(sid, 20, labels=("chair",), texts=("50% OFF",))
    c = evidence(sid, 30, labels=("car",), texts=())
    for ev in (a, b, c):
        put(memory, ev)
    ids = lambda q: [e.frame_id for e in memory.query(sid, q).observations]  # noqa: E731
    assert ids(ObservationQuery(labels=("Door", "chair"))) == [a.frame_id, b.frame_id]
    assert ids(ObservationQuery(text="50%")) == [b.frame_id]  # LIKE wildcard is escaped
    assert ids(ObservationQuery(text="%")) == [b.frame_id]
    # since inclusive, until exclusive
    assert ids(ObservationQuery(since=b.captured_at, until=a.captured_at)) == [b.frame_id]
    assert ids(ObservationQuery(since=c.captured_at, until=b.captured_at)) == [c.frame_id]


def test_sessions_never_mix(memory) -> None:
    a, b = uuid4(), uuid4()
    put(memory, evidence(a, 1, labels=("cat",)))
    assert memory.query(b, ObservationQuery(labels=("cat",))).observations == []
    assert memory.query(b, ObservationQuery()).observations == []
    memory.delete_session(a) if isinstance(memory, InMemoryVisualMemory) else None


def test_text_only_filter_keeps_older_ocr_without_empty_frames(memory) -> None:
    sid = uuid4()
    text = evidence(sid, 10, texts=("خروج",))
    put(memory, text)
    put(memory, evidence(sid, 11, texts=()))
    assert [f.frame_id for f in memory.query(sid, ObservationQuery(has_text=True)).observations] == [text.frame_id]


def test_cursor_validation() -> None:
    memory = InMemoryVisualMemory()
    with pytest.raises(InvalidCursor):
        ObservationQuery(cursor="not-a-cursor")
    desc_cursor = encode_cursor(NOW, uuid4(), "desc")
    with pytest.raises(InvalidCursor):
        ObservationQuery(cursor=desc_cursor, order="asc")  # direction mismatch
    with pytest.raises(InvalidQuery):
        ObservationQuery(since=NOW, until=NOW - timedelta(seconds=1))
    with pytest.raises(InvalidQuery):
        ObservationQuery(since=datetime(2026, 1, 1))  # naive
    with pytest.raises(InvalidQuery):
        ObservationQuery(labels=tuple(f"l{i}" for i in range(11)))
    assert ObservationQuery(limit=10_000).limit == 100
    assert memory.query(uuid4(), ObservationQuery(cursor=desc_cursor)).observations == []


def test_postgres_query_is_parameterised_and_session_scoped() -> None:
    store = QueryRowStore()
    memory = PostgresVisualMemory(store)
    sid = uuid4()
    put(memory, evidence(sid, 1, texts=("x'); DROP TABLE visual_observations;--",)))
    memory.query(sid, ObservationQuery(text="'); DROP", labels=("door",)))
    for sql, params in store.reads:
        assert "DROP" not in sql and str(sid) not in sql
        assert params[2 if sql in (QUERY_DESC, QUERY_ASC) else 0] == sid
    assert isinstance(store.reads[0][1][2], UUID)
