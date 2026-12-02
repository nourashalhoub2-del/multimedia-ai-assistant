"""Worker cancellation and diagnostic counters contain no private data."""
import asyncio
import threading
from types import SimpleNamespace

import pytest

from app.db.worker import drained_thread_call
from app.services.memory.cleanup import VisualMemoryCleanupWorker
from app.services.sessions.cleanup import SessionCleanupWorker
from app.services.storage.private_images import PrivateImageStorage
from tests.fixtures.evidence import sample_pipeline_evidence


def test_metadata_cleanup_failure_does_not_skip_image_cleanup():
    calls = []

    def fail(now):
        raise TimeoutError("private connection details")

    def images(now):
        calls.append(now)
        return 2

    worker = VisualMemoryCleanupWorker(SimpleNamespace(purge_expired=fail),
        images=SimpleNamespace(purge_expired=images), interval_seconds=.01)

    async def scenario():
        worker.start()
        for _ in range(100):
            if calls:
                break
            await asyncio.sleep(.005)
        await worker.stop()

    asyncio.run(scenario())
    assert calls and worker.images_cleared >= 2
    assert worker.failures and worker.lock_timeouts
    assert not worker.metrics()["running"]
    assert "private" not in str(worker.metrics())


def test_session_worker_stop_drains_its_sql_thread_before_returning():
    entered, release = threading.Event(), threading.Event()
    registry = SimpleNamespace(purge_expired=lambda **kwargs: None)
    worker = SessionCleanupWorker(registry, retention_seconds=1, interval_seconds=.001, batch_limit=1)

    def run():
        entered.set()
        assert release.wait(3)

    worker.run_once = run

    async def scenario():
        worker.start()
        for _ in range(100):
            if entered.is_set():
                break
            await asyncio.sleep(.005)
        assert entered.is_set()
        stopped = asyncio.create_task(worker.stop())
        await asyncio.sleep(.01)
        assert not stopped.done()
        release.set()
        await stopped

    try:
        asyncio.run(scenario())
    finally:
        release.set()


def test_image_rejection_counters_and_logs_do_not_expose_exception(caplog):
    def connect():
        raise RuntimeError("secret-password-and-scene")

    images = PrivateImageStorage(connect)
    try:
        ev = sample_pipeline_evidence()
        assert not images.store(ev, object())
        assert not images.submit(ev, None)
        assert images.metrics() == {"storage_error": 1, "no_preview": 1}
        assert "secret-password-and-scene" not in caplog.text
    finally:
        images.close()


def test_drained_thread_propagates_uncancelled_failures():
    def fail():
        raise ValueError("fixture")

    async def scenario():
        with pytest.raises(ValueError):
            await drained_thread_call(fail)
    asyncio.run(scenario())
