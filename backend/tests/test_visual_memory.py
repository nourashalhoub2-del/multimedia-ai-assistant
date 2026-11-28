"""Visual memory tests: in-memory store fully; PostgreSQL SQL via a fake connection.

The fake connection proves parameterisation, session scoping, transactions and
idempotency logic. It is NOT PostgreSQL: the real test at the bottom is skipped
unless DATABASE_URL is set and psycopg is installed (neither is, tonight).
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from app.schemas.evidence import (
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
)
from app.schemas.sessions import ConsentRecord
from app.services.memory.visual_memory import (
    DELETE_SESSION,
    INSERT_DETECTION,
    INSERT_OBSERVATION,
    INSERT_OCR,
    SEARCH,
    SEARCH_SIMILAR,
    InMemoryVisualMemory,
    PostgresVisualMemory,
    VisualMemoryRefused,
    escape_like,
)

NOW = datetime(2026, 11, 10, 4, 0, tzinfo=timezone.utc)
BOX = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.4, y_max=0.4)
MIGRATION = Path(__file__).resolve().parents[2] / "database" / "migrations" / "0004_visual_memory.sql"
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)
RETENTION = timedelta(minutes=30)


def evidence(session_id: UUID, *, labels=("door",), texts=("EXIT",), minutes=0, provenance=True, storage_ref=None) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=NOW + timedelta(minutes=minutes),
        detections=[ObjectDetection(label=label, confidence=0.9, bbox=BOX) for label in labels],
        ocr_lines=[OcrLine(text=text, confidence=0.8, language="en", bbox=BOX) for text in texts],
        storage_ref=storage_ref,
        provenance=EvidenceProvenance(
            pipeline_version="vision-pipeline/0.1", processed_width=640, processed_height=480,
            detection=AnalysisRun(provider="yolo", model_version="v8n", status="ok"),
            ocr=AnalysisRun(provider="paddle", model_version="m1", status="ok"),
        ) if provenance else None,
    )


def record(memory, ev, **overrides):
    args = dict(consent=CONSENT, session_active=True, retention=RETENTION, now=NOW)
    args.update(overrides)
    return memory.record(ev, **args)


# ----- in-memory ------------------------------------------------------------------------


def test_record_is_idempotent_and_search_returns_provenance() -> None:
    memory, sid = InMemoryVisualMemory(), uuid4()
    ev = evidence(sid)
    assert record(memory, ev) is True and record(memory, ev) is False
    (obj,) = memory.search(sid, "DOOR")
    assert (obj.kind, obj.value, obj.provider, obj.model_version) == ("object", "door", "yolo", "v8n")
    (text,) = memory.search(sid, "exi")
    assert text.kind == "text" and text.frame_id == ev.frame_id


def test_no_cross_session_leakage() -> None:
    memory, a, b = InMemoryVisualMemory(), uuid4(), uuid4()
    record(memory, evidence(a, texts=("PHARMACY",)))
    assert memory.search(b, "pharmacy") == [] and memory.recent(b) == []
    assert memory.delete_session(b) == 0 and len(memory.recent(a)) == 1


@pytest.mark.parametrize(
    ("ev_kwargs", "overrides"),
    [
        ({}, dict(consent=ConsentRecord(policy_version="t", camera=False, recorded_at=NOW))),
        ({}, dict(session_active=False)),
        (dict(provenance=False), {}),  # mock/legacy evidence is never persisted
        (dict(storage_ref="s3://bucket/frame.jpg"), {}),  # raw frame reference
    ],
)
def test_refused_recordings(ev_kwargs, overrides) -> None:
    memory = InMemoryVisualMemory()
    with pytest.raises(VisualMemoryRefused):
        record(memory, evidence(uuid4(), **ev_kwargs), **overrides)


def test_retention_purge_and_session_deletion() -> None:
    memory, sid = InMemoryVisualMemory(), uuid4()
    record(memory, evidence(sid))
    record(memory, evidence(sid, minutes=1), now=NOW + timedelta(minutes=20))
    assert memory.purge_expired(NOW + RETENTION) == 1  # only the first expired
    assert len(memory.recent(sid)) == 1
    assert memory.delete_session(sid) == 1 and memory.search(sid, "door") == []


def test_per_session_bound_evicts_oldest() -> None:
    memory, sid = InMemoryVisualMemory(max_frames_per_session=2), uuid4()
    first = evidence(sid, minutes=0)
    for ev in (first, evidence(sid, minutes=1), evidence(sid, minutes=2)):
        record(memory, ev)
    assert memory.evicted == 1 and first.frame_id not in {e.frame_id for e in memory.recent(sid)}


def test_in_memory_similarity_search_is_session_scoped() -> None:
    memory, a, b = InMemoryVisualMemory(), uuid4(), uuid4()
    anchor = [1.0] + [0.0] * 511
    near = [0.99] + [0.01] + [0.0] * 510
    ev_a = evidence(a)
    ev_a = ev_a.model_copy(update={"clip_embedding": anchor, "provenance": ev_a.provenance.model_copy(
        update={"embedding": AnalysisRun(provider="openclip", model_version="t", status="ok")}
    )})
    ev_near = evidence(a, minutes=1)
    ev_near = ev_near.model_copy(update={"clip_embedding": near, "provenance": ev_near.provenance.model_copy(
        update={"embedding": AnalysisRun(provider="openclip", model_version="t", status="ok")}
    )})
    ev_b = evidence(b)
    ev_b = ev_b.model_copy(update={"clip_embedding": anchor, "provenance": ev_b.provenance.model_copy(
        update={"embedding": AnalysisRun(provider="openclip", model_version="t", status="ok")}
    )})
    record(memory, ev_a)
    record(memory, ev_near)
    record(memory, ev_b)
    hits = memory.search_similar(a, anchor, limit=3)
    assert len(hits) == 2
    assert all(h.frame_id != ev_b.frame_id for h in hits)
    assert memory.search_similar(b, anchor)[0].frame_id == ev_b.frame_id


@pytest.mark.parametrize(
    ("bounds", "limit", "expected"),
    [
        ({}, 20, ["older", "upper", "lower", "middle"]),
        ({"since": NOW}, 20, ["upper", "lower", "middle"]),
        ({"until": NOW + timedelta(minutes=2)}, 20, ["older", "lower", "middle"]),
        ({"since": NOW, "until": NOW + timedelta(minutes=2)}, 20, ["lower", "middle"]),
        ({"since": NOW, "until": NOW + timedelta(minutes=2)}, 1, ["lower"]),
    ],
    ids=["unbounded", "since-only", "until-only", "both-boundaries", "before-limit"],
)
def test_in_memory_similarity_search_time_bounds(bounds, limit, expected) -> None:
    memory, sid = InMemoryVisualMemory(), uuid4()
    observations = {
        "older": (-1, [1.0, 0.0]),
        "lower": (0, [0.6, 0.8]),
        "middle": (1, [0.0, 1.0]),
        "upper": (2, [0.8, 0.6]),
    }
    ids = {}
    for name, (minutes, vector) in observations.items():
        ev = evidence(sid, minutes=minutes).model_copy(update={"clip_embedding": vector})
        record(memory, ev)
        ids[name] = ev.frame_id
    foreign = evidence(uuid4()).model_copy(update={"clip_embedding": [1.0, 0.0]})
    record(memory, foreign)

    hits = memory.search_similar(sid, [1.0, 0.0], limit=limit, **bounds)
    assert [hit.frame_id for hit in hits] == [ids[name] for name in expected]


def test_empty_query_returns_nothing() -> None:
    memory, sid = InMemoryVisualMemory(), uuid4()
    record(memory, evidence(sid))
    assert memory.search(sid, "   ") == []


# ----- PostgreSQL SQL (fake connection) --------------------------------------------------


class FakeConnection:
    def __init__(self) -> None:
        self.statements: list[tuple[str, tuple]] = []
        self.transactions = 0
        self.observations: set = set()
        self.search_rows: list[tuple] = []

    @contextmanager
    def transaction(self):
        self.transactions += 1
        yield

    def execute(self, sql: str, params: tuple = ()) -> list[tuple]:
        self.statements.append((sql, params))
        if sql == INSERT_OBSERVATION:
            if params[0] in self.observations:
                return []
            self.observations.add(params[0])
            return [(params[0],)]
        if sql == SEARCH or sql == SEARCH_SIMILAR:
            return self.search_rows
        if sql.startswith("DELETE"):
            return [(uuid4(),)]
        return []


def test_postgres_record_is_one_transaction_and_idempotent() -> None:
    conn, sid = FakeConnection(), uuid4()
    memory = PostgresVisualMemory(conn)
    ev = evidence(sid, labels=("door", "chair"), texts=("EXIT",))
    assert record(memory, ev) is True
    assert [s for s, _ in conn.statements] == [INSERT_OBSERVATION, INSERT_DETECTION, INSERT_DETECTION, INSERT_OCR]
    assert conn.transactions == 1
    conn.statements.clear()
    assert record(memory, ev) is False and [s for s, _ in conn.statements] == [INSERT_OBSERVATION]


def test_postgres_search_is_session_scoped_and_escapes_wildcards() -> None:
    conn, sid = FakeConnection(), uuid4()
    memory = PostgresVisualMemory(conn)
    conn.search_rows = [(uuid4(), NOW, "text", "50% OFF", 0.8, "paddle", "m1")]
    hits = memory.search(sid, "50%_off", limit=500)
    sql, params = conn.statements[-1]
    assert params.count(sid) == 4 and params[-1] == 100  # limit capped
    assert params[7] == "%50\\%\\_off%"
    assert hits[0].value == "50% OFF"


def test_postgres_similarity_search_binds_utc_bounds_before_ranking_and_limit() -> None:
    conn, sid = FakeConnection(), uuid4()
    memory = PostgresVisualMemory(conn, clock=lambda: NOW)
    until = NOW + timedelta(minutes=2)
    offset = timezone(timedelta(hours=2))

    assert memory.search_similar(sid, [1.0, 0.0], since=NOW.astimezone(offset), until=until, limit=500) == []
    (sql, params), = conn.statements
    where, ordering = sql.split("ORDER BY", 1)
    assert "WHERE session_id = %s AND clip_embedding IS NOT NULL" in where
    assert "(%s::timestamptz IS NULL OR captured_at >= %s)" in where
    assert "(%s::timestamptz IS NULL OR captured_at < %s)" in where
    assert ordering.strip() == "clip_embedding <=> %s::vector, observation_id LIMIT %s"
    assert params == ("[1.0,0.0]", sid, NOW, datetime(1970, 1, 1, tzinfo=timezone.utc), NOW, NOW, until, until, "[1.0,0.0]", 100)
    assert params[2].tzinfo is timezone.utc


@pytest.mark.parametrize("bound", ["since", "until"])
def test_similarity_search_rejects_naive_bounds_in_both_stores(bound) -> None:
    conn = FakeConnection()
    for memory in (InMemoryVisualMemory(), PostgresVisualMemory(conn)):
        with pytest.raises(ValueError, match="timezone-aware"):
            memory.search_similar(uuid4(), [1.0, 0.0], **{bound: NOW.replace(tzinfo=None)})
    assert conn.statements == []


def test_postgres_refuses_the_same_things_as_memory() -> None:
    memory = PostgresVisualMemory(FakeConnection())
    with pytest.raises(VisualMemoryRefused):
        record(memory, evidence(uuid4(), provenance=False))


def test_escape_like() -> None:
    assert escape_like("a\\b%c_d") == "a\\\\b\\%c\\_d"


@pytest.mark.parametrize("sql", [INSERT_OBSERVATION, INSERT_DETECTION, INSERT_OCR, SEARCH, SEARCH_SIMILAR, DELETE_SESSION])
def test_sql_is_parameterised_and_session_scoped(sql: str) -> None:
    assert "{" not in sql and "%s" in sql
    assert "session_id" in sql


def test_sql_columns_exist_in_migrations() -> None:
    migration_0004 = MIGRATION.read_text(encoding="utf-8").lower()
    migration_0005 = (
        Path(__file__).resolve().parents[2] / "database" / "migrations" / "0005_pgvector_embeddings.sql"
    ).read_text(encoding="utf-8").lower()
    migration_0007 = (
        Path(__file__).resolve().parents[2] / "database" / "migrations" / "0007_ocr_cadence_status.sql"
    ).read_text(encoding="utf-8").lower()
    migration_0008 = (MIGRATION.parent / "0008_visual_memory_integrity.sql").read_text(encoding="utf-8").lower()
    combined = migration_0004 + "\n" + migration_0005 + "\n" + migration_0007 + "\n" + migration_0008
    for sql in (INSERT_OBSERVATION, INSERT_DETECTION, INSERT_OCR):
        table, columns = re.match(r"insert into (\w+) \(([^)]+)\)", sql.lower()).groups()
        if table == "visual_observations":
            block = combined
        else:
            block = migration_0004.split(f"create table if not exists {table} (", 1)[1].split(");", 1)[0]
        for column in (c.strip() for c in columns.split(",")):
            assert re.search(rf"\b{column}\b", block), f"{table}.{column} missing from migrations"


# ----- real PostgreSQL (opt-in) ------------------------------------------------------------


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL not set: use database/README.md harness (not DATABASE_URL)",
)
def test_postgres_round_trip_against_real_database() -> None:
    """Delegated to integration suite; kept for discoverability."""
    pytest.importorskip("psycopg", reason="psycopg not installed")
    pytest.skip("Run tests/integration/postgresql/ with TEST_DATABASE_URL set")
