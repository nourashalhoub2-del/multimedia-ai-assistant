"""Real shared-connection interleavings; only disposable test databases."""
import threading
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from psycopg.pq import TransactionStatus

from app.db.psycopg_adapter import connect_sql
from app.db.worker import drained_thread_call
from app.services.memory.cleanup import VisualMemoryCleanupWorker
from app.services.memory.visual_memory import PostgresVisualMemory
from app.services.vision.ingestion import FrameIngestionService
from app.schemas.evidence import Uncertainty
from app.schemas.questions import QuestionResponse
from tests.integration.postgresql.test_private_image_storage import images_world, TTL

pytestmark = pytest.mark.postgresql


def overlap(db):
    entered = threading.Event()
    attempted = threading.Event()
    first_done = threading.Event()
    errors = []

    def second():
        attempted.set()
        try:
            with db.transaction():
                entered.set()
                assert first_done.wait(3)
        except BaseException as exc:
            errors.append(type(exc).__name__)

    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            with db.transaction():
                db.execute("SELECT 1")
                future = pool.submit(second)
                assert attempted.wait(3)
                crossed = entered.wait(.15)
        except BaseException as exc:
            errors.append(type(exc).__name__)
        finally:
            first_done.set()
        future.result(timeout=3)
    return crossed, errors


def test_shared_adapter_does_not_cross_transaction_owners(pg_migrated):
    db, conn = connect_sql(pg_migrated)
    conn.autocommit = True
    try:
        crossed, errors = overlap(db)
        # Before the fix: second enters A's transaction as a SAVEPOINT; A exits
        # first and raises OutOfOrderTransactionNesting. Both scopes then fail.
        assert (crossed, errors) == (False, [])
        assert conn.info.transaction_status == TransactionStatus.IDLE
    finally:
        conn.close()


def test_legacy_interleaving_reproduces_nesting_errors_and_open_transaction(pg_migrated):
    # Exact pre-fix adapter, deliberately confined to this disposable database.
    conn = psycopg.connect(pg_migrated, autocommit=True)

    class LegacyAdapter:
        @contextmanager
        def transaction(self):
            with conn.transaction():
                yield

        def execute(self, query):
            return conn.execute(query).fetchall()

    try:
        crossed, errors = overlap(LegacyAdapter())
        assert crossed and "OutOfOrderTransactionNesting" in errors
        # A's exit failed while B's SAVEPOINT was on top. Neither successful
        # Python context exit commits the server-side outer transaction.
        assert conn.info.transaction_status == TransactionStatus.INTRANS
    finally:
        conn.close()  # PostgreSQL rolls back the deliberately leaked test tx


@pytest.mark.parametrize("error", [RuntimeError, asyncio.CancelledError])
def test_read_and_nested_rollback_leave_connection_idle(pg_migrated, error):
    db, conn = connect_sql(pg_migrated)
    try:
        db.execute("CREATE TEMP TABLE ownership_probe (value integer)")
        assert conn.info.transaction_status == TransactionStatus.IDLE
        with pytest.raises(error):
            with db.transaction():
                db.execute("INSERT INTO ownership_probe VALUES (1)")
                with db.transaction():
                    db.execute("INSERT INTO ownership_probe VALUES (2)")
                raise error()
        assert conn.info.transaction_status == TransactionStatus.IDLE
        assert db.execute("SELECT count(*) FROM ownership_probe") == [(0,)]
        with pytest.raises(psycopg.errors.DivisionByZero):
            with db.transaction():
                db.execute("SELECT 1/0")
        assert db.execute("SELECT 1") == [(1,)]
        assert conn.info.transaction_status == TransactionStatus.IDLE
    finally:
        conn.close()


def test_ownership_wait_is_bounded(images_world):
    w = images_world
    assert w.registry._lock is w.db.ownership_lock
    entered = threading.Event()
    release = threading.Event()
    w.db.ownership_lock._timeout = .04

    def hold():
        with w.db.transaction():
            entered.set()
            assert release.wait(3)

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(hold)
        try:
            assert entered.wait(3)
            with pytest.raises(TimeoutError):
                w.registry.get_session(w.session.session_id)
            with pytest.raises(TimeoutError):
                w.memory.search(w.session.session_id, "door")
        finally:
            release.set()
        future.result(timeout=3)
    assert w.conn.info.transaction_status == TransactionStatus.IDLE


def test_concurrent_ingestion_refresh_qa_images_and_cleanup(images_world):
    w = images_world
    ev = w.seed()
    store = w.registry.build_session_store(max_frames_per_session=100, retention=TTL)
    store.add_frame(ev)
    cleanup_db, cleanup_conn = connect_sql(w.url)
    cleanup = PostgresVisualMemory(cleanup_db, retention=TTL, clock=w.clock)
    ingest = FrameIngestionService(registry=w.registry, store=store, visual_memory=w.memory,
        runtime=None, min_interval_ms=1000, rate_limit_per_minute=60, max_concurrent=1,
        retention=TTL, clock=w.clock)
    w.clock.advance(1)
    start = threading.Barrier(6)

    def run(role):
        start.wait(timeout=5)
        for i in range(12):
            if role == "ingest":
                evidence = ev.model_copy(update={"frame_id": uuid4(), "captured_at": w.clock()})
                assert ingest._store_if_still_consented(w.session.session_id, SimpleNamespace(evidence=evidence))
            elif role == "refresh":
                evidence = ev.model_copy(update={"captured_at": ev.captured_at + timedelta(milliseconds=i+1)})
                ingest._refresh_near_duplicate(w.session.session_id, ev,
                    SimpleNamespace(evidence=evidence, preview_rgb=None))
            elif role == "qa":
                answer = QuestionResponse(answer_id=uuid4(), session_id=w.session.session_id,
                    question_text="Fixture", answer_text="Fixture", language="ar" if i%2 else "en",
                    uncertainty=Uncertainty(level="low", message="Fixture"), evidence_refs=[], created_at=w.clock())
                store.add_question_answer(answer)
                store.list_history(w.session.session_id)
                w.memory.search(w.session.session_id, "EXIT")
            elif role == "registry":
                w.registry.authenticate(w.token)
                w.registry.get_session(w.session.session_id)
            elif role == "images":
                w.images.store(ev, w.preview)  # refresh may legitimately invalidate this snapshot
            else:
                cleanup.purge_expired(w.clock())
                w.images.purge_expired(w.clock())

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(run, role) for role in ("ingest", "refresh", "qa", "registry", "images", "cleanup")]
            for future in futures:
                future.result(timeout=15)
        assert len(store.list_history(w.session.session_id).items) == 12
        assert len(store.list_recent_frame_evidence(w.session.session_id, limit=100)) == 13
        assert w.conn.info.transaction_status == cleanup_conn.info.transaction_status == TransactionStatus.IDLE
        assert w.images.metrics().get("storage_error", 0) == 0
        # Independent observer: all commits visible, no idle transactions or SQL lock waits.
        assert cleanup_db.execute("SELECT count(*) FROM visual_observations WHERE session_id=%s",
                                  (w.session.session_id,)) == [(13,)]
        assert cleanup_db.execute("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
            "AND application_name='viewsense' AND pid<>pg_backend_pid() "
            "AND (state LIKE 'idle in transaction%%' OR wait_event_type='Lock')") == [(0,)]
    finally:
        cleanup_conn.close()


def test_image_lock_timeout_releases_slot_and_recovers(images_world):
    w = images_world
    ev = w.seed()
    blocker_db, blocker = connect_sql(w.url)
    w.images._connect = lambda: connect_sql(w.url, lock_timeout_ms=40)
    try:
        with blocker_db.transaction():
            blocker_db.execute("SELECT session_id FROM assistant_sessions WHERE session_id=%s FOR UPDATE",
                               (w.session.session_id,))
            assert not w.images.store(ev, w.preview)
        assert w.images.metrics()["lock_timeout"] == 1
        assert w.images.store(ev, w.preview)
        w.consent(image_storage=False)
        assert not w.images.store(ev, w.preview)
        assert w.images.metrics()["consent_or_session_denied"] == 1
        assert w.images.read(w.session.session_id, ev.frame_id) is None
        assert w.conn.info.transaction_status == TransactionStatus.IDLE
    finally:
        blocker.close()


def test_cleanup_lock_timeout_retries_then_deletes_due_rows(images_world):
    w = images_world
    ev = w.seed()
    w.clock.advance(180)
    cleanup_db, cleanup_conn = connect_sql(w.url, lock_timeout_ms=40)
    cleanup = PostgresVisualMemory(cleanup_db, retention=TTL, clock=w.clock)
    worker = VisualMemoryCleanupWorker(cleanup, interval_seconds=.01, clock=w.clock, images=w.images)

    async def scenario():
        with w.db.transaction():
            w.db.execute("SELECT observation_id FROM visual_observations WHERE observation_id=%s FOR UPDATE",
                         (ev.frame_id,))
            worker.start()
            for _ in range(200):
                if worker.failures:
                    break
                await asyncio.sleep(.005)
            assert worker.failures and worker.lock_timeouts
            assert cleanup_conn.info.transaction_status == TransactionStatus.IDLE
        for _ in range(200):
            if worker.runs:
                break
            await asyncio.sleep(.005)
        await worker.stop()

    try:
        asyncio.run(scenario())
        assert worker.runs and worker.rows_purged == 1
        assert w.db.execute("SELECT count(*) FROM visual_observations WHERE observation_id=%s", (ev.frame_id,)) == [(0,)]
        assert cleanup_conn.info.transaction_status == TransactionStatus.IDLE
    finally:
        cleanup_conn.close()


def test_async_cancellation_drains_and_rolls_back_even_when_repeated(pg_migrated):
    db, conn = connect_sql(pg_migrated)
    entered = threading.Event()
    release = threading.Event()
    db.execute("CREATE TEMP TABLE cancelled_probe (value integer)")

    def write():
        with db.transaction():
            db.execute("INSERT INTO cancelled_probe VALUES (1)")
            entered.set()
            assert release.wait(3)

    async def scenario():
        task = asyncio.create_task(drained_thread_call(write))
        for _ in range(200):
            if entered.is_set():
                break
            await asyncio.sleep(.005)
        assert entered.is_set()
        task.cancel()
        await asyncio.sleep(.01)
        task.cancel()
        await asyncio.sleep(.01)
        assert not task.done()  # thread still owns its transaction
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    try:
        asyncio.run(scenario())
        assert conn.info.transaction_status == TransactionStatus.IDLE
        assert db.execute("SELECT count(*) FROM cancelled_probe") == [(0,)]
    finally:
        release.set()
        conn.close()


def test_statement_timeout_rolls_back_and_connection_recovers(pg_migrated):
    db, conn = connect_sql(pg_migrated, statement_timeout_ms=40)
    try:
        with pytest.raises(psycopg.errors.QueryCanceled):
            with db.transaction():
                db.execute("SELECT pg_sleep(.2)")
        assert conn.info.transaction_status == TransactionStatus.IDLE
        assert db.execute("SELECT 1") == [(1,)]
    finally:
        conn.close()


def test_revocation_during_background_image_write_cannot_restore_pixels(images_world, monkeypatch):
    w = images_world
    ev = w.seed()
    entered, release = threading.Event(), threading.Event()
    original = w.images._anonymizer.anonymize

    def paused(*args):
        jpeg = original(*args)
        entered.set()
        assert release.wait(3)
        return jpeg

    monkeypatch.setattr(w.images._anonymizer, "anonymize", paused)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(w.images.store, ev, w.preview)
        try:
            assert entered.wait(3)
            w.consent(image_storage=False)
        finally:
            release.set()
        assert not result.result(timeout=3)
    assert w.images.metrics()["consent_changed"] == 1
    assert w.images.read(w.session.session_id, ev.frame_id) is None
    assert not w.registry.get_session(w.session.session_id).consent.image_storage
    assert w.conn.info.transaction_status == TransactionStatus.IDLE


def test_background_image_slot_recovers_after_lock_timeout(images_world):
    w = images_world
    ev = w.seed()
    w.images._connect = lambda: connect_sql(w.url, lock_timeout_ms=40)
    blocker_db, blocker = connect_sql(w.url)

    async def wait_for_count(key):
        for _ in range(200):
            if w.images.metrics().get(key, 0):
                return
            await asyncio.sleep(.005)
        pytest.fail("bounded image work did not finish")

    async def scenario():
        with blocker_db.transaction():
            blocker_db.execute("SELECT session_id FROM assistant_sessions WHERE session_id=%s FOR UPDATE",
                               (w.session.session_id,))
            assert w.images.submit(ev, w.preview)
            await wait_for_count("lock_timeout")
        # Completion callbacks release the single bounded slot.
        for _ in range(200):
            if w.images.submit(ev, w.preview):
                break
            await asyncio.sleep(.005)
        await wait_for_count("stored")

    try:
        asyncio.run(scenario())
        assert w.images.read(w.session.session_id, ev.frame_id) is not None
    finally:
        blocker.close()
