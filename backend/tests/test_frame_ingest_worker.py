"""Task 38 — frame ingest background worker."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.services.vision.ingest_worker import FrameIngestJob, FrameIngestWorker


class _FakeIngestion:
    def __init__(self) -> None:
        self.calls = 0
        self.last_kwargs = None

    def ingest(self, **kwargs):  # noqa: ANN003
        self.calls += 1
        self.last_kwargs = kwargs
        from app.services.vision.ingestion import IngestOutcome

        return IngestOutcome(
            status="complete",
            frame_id=uuid4(),
            evidence=None,
            issues=(),
            quality_issues=(),
            timings_ms={},
            stored=True,
        )


@pytest.mark.asyncio
async def test_worker_processes_job_without_blocking_caller() -> None:
    ingestion = _FakeIngestion()
    worker = FrameIngestWorker(ingestion, queue_max=2)
    worker.start()
    job = FrameIngestJob(
        session_id=uuid4(),
        image_bytes=b"\xff\xd8\xff" + b"x" * 200,
        content_type="image/jpeg",
        captured_at=datetime.now(timezone.utc),
        run_ocr=False,
    )
    assert worker.submit(job) is True
    await asyncio.sleep(0.05)
    await worker.stop()
    assert ingestion.calls == 1
    assert ingestion.last_kwargs["run_ocr"] is False
    assert worker.stats.processed == 1


@pytest.mark.asyncio
async def test_worker_drops_when_queue_full() -> None:
    ingestion = _FakeIngestion()

    def slow_ingest(**kwargs):  # noqa: ANN003
        import time
        from app.services.vision.ingestion import IngestOutcome

        time.sleep(0.2)
        return IngestOutcome(
            status="complete",
            frame_id=uuid4(),
            evidence=None,
            issues=(),
            quality_issues=(),
            timings_ms={},
            stored=True,
        )

    ingestion.ingest = slow_ingest  # type: ignore[method-assign]
    worker = FrameIngestWorker(ingestion, queue_max=1)
    worker.start()
    job = FrameIngestJob(
        session_id=uuid4(),
        image_bytes=b"bytes",
        content_type="image/jpeg",
        captured_at=datetime.now(timezone.utc),
    )
    assert worker.submit(job) is True
    assert worker.submit(job) is False
    assert worker.stats.dropped_queue_full == 1
    await worker.stop()
