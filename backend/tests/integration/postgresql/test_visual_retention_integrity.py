"""Phase 7C: real PostgreSQL evidence coherence and observation-clock TTL."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest

from app.db.psycopg_adapter import connect_sql
from app.schemas.evidence import AnalysisRun, ObjectDetection, Uncertainty
from app.schemas.questions import QuestionResponse
from app.schemas.sessions import ConsentInput
from app.services.memory.cleanup import VisualMemoryCleanupWorker
from app.services.memory.query import ObservationQuery
from app.services.memory.visual_memory import InMemoryVisualMemory, PostgresVisualMemory
from app.services.sessions.postgres_registry import PostgresSessionRegistry
from tests.fixtures.evidence import sample_pipeline_evidence

pytestmark = pytest.mark.postgresql
TTL = timedelta(seconds=180)


@pytest.fixture
def setup_memory(pg_conn, pg_sql, fake_clock):
    pg_conn.autocommit = True
    registry = PostgresSessionRegistry(
        pg_sql, pg_conn, session_ttl_seconds=7200, viewer_grant_ttl_seconds=3600,
        max_viewer_grants=2, metadata_retention_seconds=3600, clock=fake_clock,
    )
    return (registry, registry.build_session_store(max_frames_per_session=50, retention=TTL),
            registry.build_visual_memory(retention=TTL), fake_clock)


def observation(registry, store, memory, clock):
    session, credential = registry.create_session(ConsentInput(policy_version="phase7c", camera=True))
    ev = sample_pipeline_evidence(frame_id=uuid4(), session_id=session.session_id, captured_at=clock.now)
    ev.clip_embedding = [1.0] + [0.0] * 511
    ev.provenance.embedding = AnalysisRun(provider="openclip", model_version="fixture", status="ok")
    assert memory.record(ev, consent=session.consent, session_active=True, retention=TTL, now=clock.now)
    store.add_frame(ev)
    return session, credential, ev


def assert_hidden(memory, store, ev):
    sid = ev.session_id
    assert memory.search(sid, "door") == []
    assert memory.search(sid, "EXIT") == []
    assert memory.recent(sid) == []
    assert memory.fetch_observations(sid, [ev.frame_id]) == []
    for query in (ObservationQuery(), ObservationQuery(order="asc"),
                  ObservationQuery(labels=("door",)), ObservationQuery(text="EXIT")):
        assert memory.query(sid, query).observations == []
    assert memory.search_similar(sid, ev.clip_embedding) == []
    assert store.list_frames(sid).frames == []
    assert store.list_recent_frame_evidence(sid) == []


@pytest.mark.parametrize("ocr_status", ["ok", "skipped", "failed"])
def test_refresh_replaces_full_evidence_like_memory(setup_memory, ocr_status):
    registry, store, memory, clock = setup_memory
    session, _, ev = observation(*setup_memory)
    reference = InMemoryVisualMemory()
    reference.record(ev, consent=session.consent, session_active=True, retention=TTL, now=clock.now)
    clock.advance(10)
    updated = ev.model_copy(deep=True)
    updated.captured_at = clock.now  # a genuinely new pipeline capture, not read time
    updated.detections = [ObjectDetection(label="chair", confidence=0.7, bbox=ev.detections[0].bbox)]
    updated.ocr_lines = [] if ocr_status != "ok" else [ev.ocr_lines[0].model_copy(update={"text": "مرحبا", "language": "ar"})]
    updated.clip_embedding = [0.0, 1.0] + [0.0] * 510
    updated.provenance.pipeline_version = "vision-pipeline/refreshed"
    updated.provenance.ocr = AnalysisRun(provider="paddle", model_version="ar", status=ocr_status,
                                         issue="cadence_5s" if ocr_status == "skipped" else None)
    updated.provenance.embedding.model_version = "refreshed"
    assert reference.refresh(updated, retention=TTL, now=clock.now)
    assert memory.refresh(updated, retention=TTL, now=clock.now)
    assert store.refresh_frame(updated)
    assert memory.recent(session.session_id)[0] == reference.recent(session.session_id)[0]
    assert store.list_recent_frame_evidence(session.session_id)[0] == updated
    assert memory.search(session.session_id, "door") == []
    assert memory.search(session.session_id, "EXIT") == []
    assert memory.search(session.session_id, "chair")[0].captured_at == updated.captured_at
    hit, = memory.search_similar(session.session_id, updated.clip_embedding)
    assert abs(hit.distance) < 1e-6 and hit.embedding_model_version == "refreshed"


def test_same_capture_refresh_and_reads_cannot_renew_expiry(setup_memory, pg_conn):
    registry, store, memory, clock = setup_memory
    session, credential, ev = observation(*setup_memory)
    initial = pg_conn.execute("SELECT captured_at, recorded_at, purge_after FROM visual_observations WHERE observation_id=%s", (ev.frame_id,)).fetchone()
    clock.advance(179.999)
    for _ in range(3):
        assert memory.refresh(ev, retention=TTL, now=clock.now)
        assert memory.record(ev, consent=session.consent, session_active=True, retention=TTL, now=clock.now) is False
        assert memory.search(session.session_id, "EXIT")
        assert memory.query(session.session_id, ObservationQuery(text="EXIT")).observations
        assert memory.search_similar(session.session_id, ev.clip_embedding)
    assert pg_conn.execute("SELECT captured_at, recorded_at, purge_after FROM visual_observations WHERE observation_id=%s", (ev.frame_id,)).fetchone() == initial
    clock.advance(0.001)
    assert_hidden(memory, store, ev)  # strict boundary, BEFORE physical cleanup
    assert pg_conn.execute("SELECT count(*) FROM visual_observations WHERE observation_id=%s", (ev.frame_id,)).fetchone()[0] == 1
    assert memory.refresh(ev.model_copy(update={"captured_at": clock.now}), retention=TTL, now=clock.now) is False
    assert store.refresh_frame(ev.model_copy(update={"captured_at": clock.now})) is False
    assert registry.authenticate(credential.access_token).session_id == session.session_id


def test_refresh_clears_obsolete_children_vector_and_preserves_empty_step_provenance(setup_memory, pg_conn):
    registry, store, memory, clock = setup_memory
    _, _, ev = observation(*setup_memory)
    empty = ev.model_copy(deep=True)
    empty.detections, empty.ocr_lines, empty.clip_embedding = [], [], None
    empty.provenance.embedding = AnalysisRun(provider="openclip", status="unavailable", issue="test")
    assert memory.refresh(empty, retention=TTL, now=clock.now)
    assert memory.fetch_observations(ev.session_id, [ev.frame_id]) == [empty]
    assert memory.search(ev.session_id, "door") == []
    assert memory.search(ev.session_id, "EXIT") == []
    assert memory.search_similar(ev.session_id, ev.clip_embedding) == []
    assert pg_conn.execute("SELECT clip_embedding, embedding_provider FROM visual_observations WHERE observation_id=%s", (ev.frame_id,)).fetchone() == (None, None)


def test_profile_bounds_legacy_rows_and_rebuilds_existing_vector(setup_memory, pg_conn):
    registry, store, memory, clock = setup_memory
    _, _, ev = observation(*setup_memory)
    pg_conn.execute("UPDATE visual_observations SET evidence_json=NULL, purge_after=captured_at+interval '1 hour' WHERE observation_id=%s", (ev.frame_id,))
    reconstructed, = memory.fetch_observations(ev.session_id, [ev.frame_id])
    assert reconstructed.clip_embedding == ev.clip_embedding
    assert reconstructed.provenance.embedding.model_version == "fixture"
    clock.advance(180)
    assert_hidden(memory, store, ev)
    assert memory.purge_expired(clock.now) == 1


def test_late_processing_uses_capture_time_and_rejects_already_expired(setup_memory, pg_conn):
    registry, store, memory, clock = setup_memory
    session, _, ev = observation(*setup_memory)
    late = ev.model_copy(update={"frame_id": uuid4(), "captured_at": clock.now - timedelta(seconds=170)})
    assert memory.record(late, consent=session.consent, session_active=True, retention=TTL, now=clock.now)
    deadline, = pg_conn.execute("SELECT purge_after FROM visual_observations WHERE observation_id=%s", (late.frame_id,)).fetchone()
    assert deadline == late.captured_at + TTL
    old = late.model_copy(update={"frame_id": uuid4(), "captured_at": clock.now - TTL})
    assert not memory.record(old, consent=session.consent, session_active=True, retention=TTL, now=clock.now)
    store.add_frame(old)
    assert pg_conn.execute("SELECT count(*) FROM session_store_frames WHERE frame_id=%s", (old.frame_id,)).fetchone()[0] == 0


def test_refresh_is_atomic_and_rejects_regression_and_foreign_session(setup_memory, pg_conn):
    import psycopg

    registry, store, memory, clock = setup_memory
    _, _, ev = observation(*setup_memory)
    other, _, _ = observation(*setup_memory)
    assert not memory.refresh(ev.model_copy(update={"session_id": other.session_id}), retention=TTL, now=clock.now)
    assert not memory.refresh(ev.model_copy(update={"captured_at": ev.captured_at-timedelta(seconds=1)}), retention=TTL, now=clock.now)
    invalid = ev.model_copy(deep=True)
    invalid.detections[0].label = "x" * 65  # fails child INSERT after parent UPDATE
    with pytest.raises(psycopg.errors.StringDataRightTruncation):
        memory.refresh(invalid, retention=TTL, now=clock.now)
    assert memory.fetch_observations(ev.session_id, [ev.frame_id]) == [ev]
    assert memory.search(ev.session_id, "door")
    assert pg_conn.execute("SELECT count(*) FROM observation_detections WHERE observation_id=%s", (ev.frame_id,)).fetchone()[0] == 1


def test_restart_does_not_reset_deadline_and_background_deletes_only_due_evidence(setup_memory, pg_migrated, pg_conn):
    registry, store, memory, clock = setup_memory
    session, credential, ev = observation(*setup_memory)
    qa = QuestionResponse(answer_id=uuid4(), session_id=session.session_id,
        question_text="What is here?", answer_text="A door.", language="en",
        uncertainty=Uncertainty(level="low", message="Grounded"), evidence_refs=[], created_at=clock.now)
    store.add_question_answer(qa)
    clock.advance(30)
    other, other_credential, foreign = observation(*setup_memory)
    clock.advance(150)
    adapter, conn = connect_sql(pg_migrated)
    conn.autocommit = True
    restarted = PostgresVisualMemory(adapter, clock=clock, retention=TTL)
    assert_hidden(restarted, store, ev)
    assert restarted.fetch_observations(other.session_id, [foreign.frame_id]) == [foreign]

    async def verify_automatic_cleanup():
        worker = VisualMemoryCleanupWorker(restarted, interval_seconds=0.01, clock=clock)
        worker.start()
        try:
            for _ in range(100):
                count = pg_conn.execute("SELECT count(*) FROM visual_observations WHERE observation_id=%s", (ev.frame_id,)).fetchone()[0]
                if count == 0:
                    break
                await asyncio.sleep(0.01)
            assert count == 0 and worker.failures == 0
        finally:
            await worker.stop()

    try:
        asyncio.run(verify_automatic_cleanup())
        for table, column in (("visual_observations", "observation_id"), ("observation_detections", "observation_id"),
                              ("observation_ocr_lines", "observation_id"), ("session_store_frames", "frame_id")):
            assert pg_conn.execute(f"SELECT count(*) FROM {table} WHERE {column}=%s", (ev.frame_id,)).fetchone()[0] == 0
        assert restarted.search_similar(other.session_id, foreign.clip_embedding)
        assert store.list_history(session.session_id).items[0].answer_id == qa.answer_id
        assert registry.authenticate(credential.access_token).session_id == session.session_id
        assert registry.authenticate(other_credential.access_token).session_id == other.session_id
    finally:
        conn.close()


def test_app_wires_independent_visual_cleanup(pg_migrated, monkeypatch):
    from fastapi.testclient import TestClient
    from app.config import get_settings
    from app.main import create_app

    for name, value in dict(APP_ENV="test", DATABASE_URL=pg_migrated,
        SESSION_REGISTRY_BACKEND="postgres", SESSION_STORE_BACKEND="postgres",
        VISUAL_MEMORY_BACKEND="postgres", VISUAL_MEMORY_RETENTION_SECONDS="180",
        SESSION_CLEANUP_ENABLED="false").items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.app.state.session_cleanup is None
        assert client.app.state.visual_memory_cleanup is not None
