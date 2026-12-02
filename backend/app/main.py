"""FastAPI application entrypoint."""

import asyncio
import logging
from datetime import timedelta
from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import (
    init_alert_service,
    init_app_store,
    init_frame_ingestion,
    init_speech_runtime,
    init_visual_memory,
    init_vlm_provider,
    init_room_controller,
    init_token_rate_limiter,
    init_session_rate_limiter,
    init_semantic_search_rate_limiter,
    init_session_registry,
)
from app.services.vlm.factory import create_vlm_provider
from app.api.router import api_router
from app.config import LEGACY_AUTH_ACK_VALUE, Settings, get_settings
from app.core.handlers import register_exception_handlers
from app.core.log_redaction import install_log_redaction
from app.services.livekit.room_control import (
    LiveKitRoomController,
    RoomClosureRetryWorker,
    close_expired_rooms,
)
from app.services.livekit.room_control_factory import (
    create_room_controller,
    validate_room_control,
)
from app.services.sessions.cleanup import SessionCleanupWorker
from app.services.sessions.retention_hooks import build_retention_after_run
from app.services.sessions.factory import (
    create_session_registry,
    validate_persistence_backends,
    validate_registry_backend,
)
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.memory.factory import (
    create_in_memory_visual_memory,
    create_postgres_visual_memory,
    validate_visual_memory_backend,
)
from app.services.storage.factory import create_session_store, validate_session_store_backend
from app.services.speech.runtime import SpeechRuntime, validate_speech_config
from app.services.vision.factory import validate_vision_config
from app.services.livekit.sampler_enablement import validate_livekit_frame_sampler
from app.services.vision.ingest_enablement import validate_internal_frame_process

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    registry = create_session_registry(settings)
    store = create_session_store(settings, registry=registry)
    init_app_store(store)
    init_session_registry(registry)
    app.state.pg_session_registry = registry if hasattr(registry, "close") else None
    init_session_rate_limiter(
        SlidingWindowRateLimiter(
            max_requests=settings.session_create_rate_limit,
            window_seconds=settings.session_create_rate_window_seconds,
        )
    )
    init_semantic_search_rate_limiter(
        SlidingWindowRateLimiter(
            max_requests=settings.semantic_search_rate_limit_per_minute,
            window_seconds=60,
        )
    )
    rooms = create_room_controller(settings)
    init_room_controller(rooms)
    init_token_rate_limiter(
        SlidingWindowRateLimiter(max_requests=settings.livekit_token_rate_limit_per_minute, window_seconds=60)
    )
    room_retry: RoomClosureRetryWorker | None = None
    if isinstance(rooms, LiveKitRoomController):
        logger.warning(
            "LIVEKIT_ROOM_CONTROL=livekit: room controller NOT verified against a real "
            "LiveKit server (D6); development/test only."
        )
        room_retry = RoomClosureRetryWorker(
            rooms, interval_seconds=settings.livekit_room_control_retry_interval_seconds
        )
        room_retry.start()
    app.state.room_closure_retry = room_retry
    if settings.media_streaming_enabled and not rooms.configured:
        logger.warning(
            "MEDIA_STREAMING_ENABLED=true without a LiveKit room controller: ending a "
            "session or withdrawing consent will NOT disconnect participants (D6). "
            "Local testing with synthetic participants only."
        )
    # App-scoped visual memory: always present (empty unless frames are ingested),
    # so questions can search the whole session and the observations API works.
    pg_visual_conn = None
    if settings.visual_memory_backend.strip().lower() == "postgres":
        from app.services.sessions.postgres_registry import PostgresSessionRegistry

        if isinstance(registry, PostgresSessionRegistry):
            visual_memory = registry.build_visual_memory(
                retention=timedelta(seconds=settings.visual_memory_retention_seconds))
            pg_visual_conn = None  # closed with registry.close()
        else:
            visual_memory, pg_visual_conn = create_postgres_visual_memory(settings)
    else:
        visual_memory = create_in_memory_visual_memory(settings)
    app.state.pg_visual_memory_conn = pg_visual_conn
    init_visual_memory(visual_memory)
    from app.services.sessions.postgres_registry import PostgresSessionRegistry
    from app.services.memory.visual_memory import PostgresVisualMemory
    from app.services.storage.private_images import PrivateImageStorage
    from app.db.psycopg_adapter import connect_sql

    images = None
    if isinstance(registry, PostgresSessionRegistry) and isinstance(visual_memory, PostgresVisualMemory):
        images = PrivateImageStorage(lambda: connect_sql(settings.database_url.strip()))
    elif settings.private_image_storage_enabled:
        raise RuntimeError("Private image storage requires PostgreSQL sessions and visual memory")
    app.state.private_images = images
    vlm_frame_cache = None
    if settings.frame_ingestion_enabled or settings.vlm_provider.strip().lower() == "local_smol":
        from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache

        vlm_frame_cache = EphemeralVlmFrameCache()
    vlm_provider = create_vlm_provider(settings, image_cache=vlm_frame_cache)
    warmup = getattr(vlm_provider, "warmup", None)
    if callable(warmup):
        await asyncio.to_thread(warmup)
    init_vlm_provider(vlm_provider)
    ingestion = None
    vision_runtime = None
    if settings.frame_ingestion_enabled:
        from app.services.vision.factory import VisionRuntime

        vision_runtime = VisionRuntime(settings)
        # Complete real model inference before ASGI advertises startup complete.
        await asyncio.to_thread(vision_runtime.warmup)
    logger.warning(
        "Effective alert settings: proactive_alerts_enabled=%s alert_proximity_only=%s "
        "frame_ingestion_enabled=%s door_min_area=%s door_min_height=%s "
        "door_min_confidence=%s wall_min_area=%s min_confidence=%s "
        "cooldown_seconds=%s closed_door_min_probability=%s",
        settings.proactive_alerts_enabled, settings.alert_proximity_only,
        settings.frame_ingestion_enabled, settings.alert_door_min_area, settings.alert_door_min_height,
        settings.alert_door_min_confidence, settings.alert_wall_min_area,
        settings.alert_min_confidence, settings.alert_cooldown_seconds, settings.alert_closed_door_min_probability,
    )
    alert_service = None
    logger.warning("Effective warning thresholds: warning_classes=%s camera_blocked_max_sharpness=%s camera_blocked_seconds=%s door_info_min_area=%s wall_min_confidence=%s sign_min_confidence=%s detector_class_min_confidence=%s blur_min_sharpness=%s",
        settings.alert_warning_classes, settings.alert_camera_blocked_max_sharpness,
        settings.alert_camera_blocked_seconds,
        settings.alert_door_info_min_area, settings.alert_wall_min_confidence, settings.alert_sign_min_confidence,
        settings.vision_detection_class_min_confidence, settings.vision_blur_min_sharpness)
    if settings.proactive_alerts_enabled:
        from app.services.alerts import AlertPolicy, ProactiveAlertService

        alert_service = ProactiveAlertService(
            AlertPolicy(
                proximity_only=settings.alert_proximity_only,
                min_confidence=settings.alert_min_confidence,
                possible_min_confidence=settings.alert_possible_min_confidence,
                cooldown_seconds=settings.alert_cooldown_seconds,
                scene_change_threshold=settings.alert_scene_change_threshold,
                closed_door_min_probability=settings.alert_closed_door_min_probability,
                closed_door_min_margin=settings.alert_closed_door_min_margin,
                detector_closed_door_min_confidence=settings.alert_door_min_confidence,
                door_min_area=settings.alert_door_min_area,
                door_min_height=settings.alert_door_min_height,
                door_info_min_area=settings.alert_door_info_min_area,
                door_state_min_margin=settings.alert_door_state_min_margin,
                door_state_strong_margin=settings.alert_door_state_strong_margin,
                wall_min_area=settings.alert_wall_min_area,
                wall_min_confidence=settings.alert_wall_min_confidence,
                sign_terms=tuple(term.strip() for term in settings.alert_sign_keywords.split(",") if term.strip()),
                sign_min_confidence=settings.alert_sign_min_confidence,
                obstacle_labels=tuple(
                    label.strip() for label in settings.alert_obstacle_classes.split(",") if label.strip()
                ),
                blocked_max_sharpness=settings.alert_camera_blocked_max_sharpness,
                blocked_min_seconds=settings.alert_camera_blocked_seconds,
                warning_classes=tuple(
                    label.strip() for label in settings.alert_warning_classes.split(",") if label.strip()
                ),
            ),
            clip_text_encoder=(
                vision_runtime.pipeline().embedder if vision_runtime is not None else None
            ),
            crop_inference=vision_runtime.pipeline().run_alert_inference if vision_runtime is not None else None,
            calibration_dir=settings.alert_door_calibration_dir or None,
        )
        logger.warning("PROACTIVE_ALERTS_ENABLED=true: proposed B-01 alert routes are mounted.")
    init_alert_service(alert_service)
    if settings.frame_ingestion_enabled:

        from app.services.vision.ingestion import FrameIngestionService

        assert vision_runtime is not None
        ingestion = FrameIngestionService(
            registry=registry,
            store=store,
            visual_memory=visual_memory,
            runtime=vision_runtime,
            min_interval_ms=settings.frame_min_interval_ms,
            rate_limit_per_minute=settings.frame_rate_limit_per_minute,
            max_concurrent=settings.frame_max_concurrent,
            retention=timedelta(seconds=settings.visual_memory_retention_seconds),
            embedding_duplicate_max_distance=settings.frame_embedding_duplicate_max_distance,
            embedding_dedup_lookback=settings.frame_embedding_dedup_lookback,
            vlm_frame_cache=vlm_frame_cache,
            alerts=alert_service,
            image_storage=images if settings.private_image_storage_enabled else None,
        )
        logger.warning(
            "FRAME_INGESTION_ENABLED=true: owner-only frame analysis route is mounted "
            "(development/test only; detector=%s, ocr=%s).",
            settings.vision_detector,
            settings.vision_ocr,
        )
    ingest_worker = None
    lk_sampler_holder: list = []

    def _sampler_on_complete(job, stored: bool) -> None:
        if lk_sampler_holder:
            lk_sampler_holder[0]._on_worker_complete(job, stored)

    if ingestion is not None and settings.frame_ingest_worker_enabled:
        from app.services.vision.ingest_worker import FrameIngestWorker

        ingest_worker = FrameIngestWorker(
            ingestion,
            queue_max=settings.frame_ingest_queue_max,
            on_complete=_sampler_on_complete if settings.livekit_frame_sampler_enabled else None,
        )
        ingest_worker.start()
        app.state.frame_ingest_worker = ingest_worker
    if ingestion is not None and settings.livekit_frame_sampler_enabled:
        from app.services.livekit.media_runtime import build_livekit_media_runtime

        from app.api.deps import init_livekit_rtc_coordinator

        lk_media_runtime = build_livekit_media_runtime(
            settings,
            registry=registry,
            ingestion=ingestion,
            ingest_worker=ingest_worker,
            loop=asyncio.get_running_loop(),
        )
        lk_sampler_holder.append(lk_media_runtime.sampler)
        app.state.livekit_media_runtime = lk_media_runtime
        if lk_media_runtime.rtc_coordinator is not None:
            await lk_media_runtime.rtc_coordinator.start()
            init_livekit_rtc_coordinator(lk_media_runtime.rtc_coordinator)
    init_frame_ingestion(ingestion)
    app.state.frame_ingestion = ingestion
    init_speech_runtime(SpeechRuntime(settings) if settings.voice_questions_enabled else None)
    if settings.access_log_redaction:
        install_log_redaction()  # again: covers loggers created by lazy imports
    cleanup: SessionCleanupWorker | None = None
    if settings.session_cleanup_enabled:
        cleanup = SessionCleanupWorker(
            registry,
            retention_seconds=settings.session_metadata_retention_seconds,
            interval_seconds=settings.session_cleanup_interval_seconds,
            batch_limit=settings.session_cleanup_batch_limit,
            on_expired_rooms=lambda names: close_expired_rooms(rooms, names),
            after_run=build_retention_after_run(
                store=store, memory=visual_memory, ingestion=ingestion
            ),
        )
        cleanup.start()
    app.state.session_cleanup = cleanup
    visual_cleanup = None
    visual_cleanup_conn = None
    if settings.visual_memory_backend.strip().lower() == "postgres":
        from app.services.memory.cleanup import VisualMemoryCleanupWorker

        # Own connection: cleanup must not share an inference transaction.
        cleanup_memory, visual_cleanup_conn = create_postgres_visual_memory(settings)
        visual_cleanup = VisualMemoryCleanupWorker(cleanup_memory, images=images)
        visual_cleanup.start()
    app.state.visual_memory_cleanup = visual_cleanup
    try:
        yield
    finally:
        if visual_cleanup is not None:
            await visual_cleanup.stop()
            visual_cleanup_conn.close()
        if images is not None:
            await asyncio.to_thread(images.close)
        ingest_worker = getattr(app.state, "frame_ingest_worker", None)
        if ingest_worker is not None:
            await ingest_worker.stop()
            app.state.frame_ingest_worker = None
        lk_runtime = getattr(app.state, "livekit_media_runtime", None)
        if lk_runtime is not None and lk_runtime.rtc_coordinator is not None:
            await lk_runtime.rtc_coordinator.stop()
        from app.api.deps import init_livekit_rtc_coordinator

        init_livekit_rtc_coordinator(None)
        app.state.livekit_media_runtime = None
        if cleanup is not None:
            await cleanup.stop()
        if room_retry is not None:
            await room_retry.stop()
        if vision_runtime is not None:
            vision_runtime.shutdown()
        pg_visual_conn = getattr(app.state, "pg_visual_memory_conn", None)
        if pg_visual_conn is not None:
            pg_visual_conn.close()
            app.state.pg_visual_memory_conn = None
        pg_registry = getattr(app.state, "pg_session_registry", None)
        if pg_registry is not None:
            pg_registry.close()
            app.state.pg_session_registry = None
        init_frame_ingestion(None)
        init_alert_service(None)
        init_visual_memory(None)
        init_speech_runtime(None)
        init_vlm_provider(None)


def _check_auth_mode(settings: Settings) -> None:
    """Refuse unsafe security configurations at startup (fail closed)."""
    if settings.session_auth_mode == "legacy":
        if not settings.is_local_environment:
            raise RuntimeError(
                "SESSION_AUTH_MODE=legacy is only permitted when APP_ENV is "
                f"'development' or 'test' (APP_ENV={settings.app_env!r})."
            )
        if settings.media_streaming_enabled:
            raise RuntimeError(
                "SESSION_AUTH_MODE=legacy cannot be combined with "
                "MEDIA_STREAMING_ENABLED=true; real media requires enforced auth."
            )
        if settings.session_auth_legacy_ack.strip() != LEGACY_AUTH_ACK_VALUE:
            raise RuntimeError(
                "SESSION_AUTH_MODE=legacy requires "
                f"SESSION_AUTH_LEGACY_ACK={LEGACY_AUTH_ACK_VALUE}."
            )
        logger.warning(
            "SESSION_AUTH_MODE=legacy: unauthenticated session access is enabled for "
            "local development only. LiveKit tokens are never issued without a "
            "session credential. Do not use with real users or media."
        )
    if settings.frame_ingestion_enabled and not settings.is_local_environment:
        raise RuntimeError(
            "FRAME_INGESTION_ENABLED=true is only permitted in development/test until "
            "the team approves the frame-ingestion contract (D12, "
            "docs/frame-ingestion-contract.md)."
        )
    if settings.voice_questions_enabled and not settings.is_local_environment:
        raise RuntimeError(
            "VOICE_QUESTIONS_ENABLED=true is only permitted in development/test "
            "(no approved speech models; no mobile microphone)."
        )
    if settings.voice_questions_enabled and settings.session_auth_mode != "enforced":
        raise RuntimeError("VOICE_QUESTIONS_ENABLED=true requires SESSION_AUTH_MODE=enforced.")
    if settings.frame_ingestion_enabled and settings.session_auth_mode != "enforced":
        raise RuntimeError("FRAME_INGESTION_ENABLED=true requires SESSION_AUTH_MODE=enforced.")
    if settings.media_streaming_enabled and not settings.is_local_environment:
        raise RuntimeError(
            "MEDIA_STREAMING_ENABLED=true is only permitted in development/test until "
            "server-side consent-withdrawal enforcement and retention controls are "
            "approved (docs/session-auth-contract.md D6, D9)."
        )


def create_app() -> FastAPI:
    settings = get_settings()
    _check_auth_mode(settings)
    validate_registry_backend(settings)
    validate_persistence_backends(settings)
    validate_session_store_backend(settings)
    validate_room_control(settings)
    validate_vision_config(settings)
    validate_visual_memory_backend(settings)
    validate_speech_config(settings)
    validate_internal_frame_process(settings)
    validate_livekit_frame_sampler(settings)
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        # NEVER Starlette debug mode: it returns full tracebacks (exception text,
        # server paths) to any client on the network. APP_DEBUG only enables
        # server-side traceback logging in development/test (handlers.py).
        debug=False,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        # Bearer tokens in the Authorization header, never cookies: credentialed
        # CORS is not needed, and with a wildcard origin it would be dangerous.
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type"],
    )

    register_exception_handlers(
        app, log_tracebacks=settings.app_debug and settings.is_local_environment
    )
    app.include_router(api_router, prefix="/api")
    if settings.access_log_redaction:
        install_log_redaction()
    if settings.frame_ingestion_enabled:
        # Not mounted at all unless explicitly enabled (D12-B).
        from app.api.v1 import frame_ingest

        app.include_router(frame_ingest.router, prefix="/api/v1")
    if settings.internal_frame_process_enabled:
        from app.api.v1 import internal_frame_process

        app.include_router(internal_frame_process.router, prefix="/api/v1")
        logger.warning(
            "INTERNAL_FRAME_PROCESS_ENABLED=true: worker route POST /api/v1/frames/process "
            "is mounted (development/test only; requires X-Internal-Api-Key)."
        )
    if settings.voice_questions_enabled:
        from app.api.v1 import voice

        app.include_router(voice.router, prefix="/api/v1")
    if settings.proactive_alerts_enabled:
        # Bonus B-01 (PROPOSED): not mounted unless explicitly enabled.
        from app.api.v1 import alerts

        app.include_router(alerts.router, prefix="/api/v1")

    return app


app = create_app()
