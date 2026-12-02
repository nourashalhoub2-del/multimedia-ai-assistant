"""Task 27 — LiveKit media runtime wiring (sampler in app lifespan)."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from app.services.livekit.media_runtime import build_livekit_media_runtime
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.vision.ingestion import FrameIngestionService
from tests.test_frame_ingestion_api import FakeDetector, FakeOcr, FakeRuntime, Monotonic


def test_lifespan_exposes_livekit_media_runtime_when_sampler_enabled(monkeypatch) -> None:
    for key, value in {
        "APP_ENV": "development",
        "SESSION_AUTH_MODE": "enforced",
        "FRAME_INGESTION_ENABLED": "true",
        "FRAME_INGEST_WORKER_ENABLED": "true",
        "MEDIA_STREAMING_ENABLED": "true",
        "LIVEKIT_FRAME_SAMPLER_ENABLED": "true",
        "LIVEKIT_API_KEY": "devkey",
        "LIVEKIT_API_SECRET": "x" * 32,
        "LIVEKIT_URL": "ws://192.168.1.119:7880",
    }.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        client.get("/api/v1/health")
        runtime = getattr(app.state, "livekit_media_runtime", None)
        assert runtime is not None
        assert runtime.sampler is not None
        assert runtime.consumer is not None
        assert runtime.rtc_package_available is True
        assert runtime.rtc_coordinator is not None
    get_settings.cache_clear()


def test_build_livekit_media_runtime_binds_worker(session_registry, memory_store, fake_clock) -> None:
    from app.config import Settings
    from app.services.vision.decoder import PillowDecoder
    from app.services.vision.pipeline import VisionPipeline
    from app.services.vision.ingest_worker import FrameIngestWorker

    mono = Monotonic()
    pipeline = VisionPipeline(
        detector=FakeDetector(),
        ocr=FakeOcr(),
        decoder=PillowDecoder(),
        clock=fake_clock,
    )
    ingestion = FrameIngestionService(
        registry=session_registry,
        store=memory_store,
        visual_memory=InMemoryVisualMemory(),
        runtime=FakeRuntime(pipeline),
        min_interval_ms=0,
        rate_limit_per_minute=60,
        max_concurrent=1,
        retention=timedelta(hours=1),
        clock=fake_clock,
        monotonic=mono,
    )
    worker = FrameIngestWorker(ingestion, queue_max=4)
    settings = Settings(
        _env_file=None,
        livekit_frame_sampler_enabled=True,
        livekit_sample_interval_ms=1000,
        livekit_sample_queue_max=4,
        livekit_ocr_interval_ms=5000,
    )
    loop = asyncio.new_event_loop()
    try:
        runtime = build_livekit_media_runtime(
            settings,
            registry=session_registry,
            ingestion=ingestion,
            ingest_worker=worker,
            loop=loop,
        )
    finally:
        loop.close()
    assert runtime.sampler._worker is worker
    assert runtime.consumer._sampler is runtime.sampler