"""LiveKit frame sampler runtime (Task 27).

When ``LIVEKIT_FRAME_SAMPLER_ENABLED`` is true (dev/test only), the API process
hosts a ``LiveKitFrameSampler`` bound to the active ``FrameIngestionService`` and
optional ``FrameIngestWorker``. The sampler accepts frames from a ``VideoTrackSource``
port (tests use ``InMemoryVideoTrackSource``; production uses an RTC adapter when
the ``livekit`` Python RTC package is approved and installed).

When the RTC package is installed, ``LiveKitRtcCoordinator`` joins assist rooms
and attaches publisher video to the stream consumer (Task 27).
"""

from __future__ import annotations

import logging
import asyncio
from math import ceil
from dataclasses import dataclass

from app.config import Settings
from app.services.livekit.frame_sampler import LiveKitFrameSampler, SamplerLimits
from app.services.livekit.rtc_subscriber import LiveKitRtcUnavailable, require_livekit_rtc_package
from app.services.livekit.room_subscriber import LiveKitRtcCoordinator
from app.services.livekit.stream_consumer import LiveKitStreamConsumer
from app.services.sessions.registry import SessionRegistry
from app.services.vision.ingest_worker import FrameIngestWorker
from app.services.vision.ingestion import FrameIngestionService

logger = logging.getLogger(__name__)


@dataclass
class LiveKitMediaRuntime:
    """Holds sampler + stream consumer for the process lifetime."""

    sampler: LiveKitFrameSampler
    consumer: LiveKitStreamConsumer
    rtc_package_available: bool
    rtc_coordinator: LiveKitRtcCoordinator | None = None


def build_livekit_media_runtime(
    settings: Settings,
    *,
    registry: SessionRegistry,
    ingestion: FrameIngestionService,
    ingest_worker: FrameIngestWorker | None,
    loop: asyncio.AbstractEventLoop | None = None,
) -> LiveKitMediaRuntime:
    limits = SamplerLimits(
        sample_interval_ms=settings.livekit_sample_interval_ms,
        queue_max=settings.livekit_sample_queue_max,
        ocr_interval_ms=settings.livekit_ocr_interval_ms,
    )
    sampler = LiveKitFrameSampler(
        registry=registry,
        ingestion=ingestion,
        limits=limits,
        ingest_worker=ingest_worker,
        # Spread analysis across the admission window instead of exhausting
        # 30/min at 1 FPS and then rejecting frames until the window recovers.
        # Preview cadence remains controlled by livekit_sample_interval_ms.
        analysis_interval_ms=max(settings.frame_min_interval_ms,
                                 ceil(60_000 / settings.frame_rate_limit_per_minute)),
    )
    consumer = LiveKitStreamConsumer(sampler)
    rtc_ok = False
    coordinator: LiveKitRtcCoordinator | None = None
    try:
        require_livekit_rtc_package()
        rtc_ok = True
        event_loop = loop if loop is not None else asyncio.get_running_loop()
        coordinator_class = LiveKitRtcCoordinator
        if settings.backend_live_anonymization_enabled:
            from app.services.livekit.privacy_relay import BackendPrivacyCoordinator
            coordinator_class = BackendPrivacyCoordinator
        coordinator = coordinator_class(
            settings=settings,
            registry=registry,
            consumer=consumer,
            loop=event_loop,
        )
        logger.info(
            "LIVEKIT_FRAME_SAMPLER_ENABLED: sampler ready with LiveKit RTC coordinator."
        )
    except LiveKitRtcUnavailable:
        logger.warning(
            "LIVEKIT_FRAME_SAMPLER_ENABLED: sampler is active but the LiveKit RTC "
            "Python package is not installed — video track subscription is NOT AVAILABLE."
        )
    return LiveKitMediaRuntime(
        sampler=sampler,
        consumer=consumer,
        rtc_package_available=rtc_ok,
        rtc_coordinator=coordinator,
    )