"""Startup validation for frame ingestion feature flags."""

from __future__ import annotations

from app.config import Settings


def validate_internal_frame_process(settings: Settings) -> None:
    if not settings.internal_frame_process_enabled:
        return
    if not settings.is_local_environment:
        raise RuntimeError(
            "INTERNAL_FRAME_PROCESS_ENABLED is only permitted when APP_ENV is "
            "development or test until the internal ingest route is team-approved."
        )
    if not settings.frame_ingestion_enabled:
        raise RuntimeError(
            "INTERNAL_FRAME_PROCESS_ENABLED requires FRAME_INGESTION_ENABLED=true "
            "(shared FrameIngestionService and vision pipeline)."
        )
    if settings.session_auth_mode != "enforced":
        raise RuntimeError(
            "INTERNAL_FRAME_PROCESS_ENABLED requires SESSION_AUTH_MODE=enforced."
        )
    if len(settings.internal_api_key.strip()) < 16:
        raise RuntimeError(
            "INTERNAL_API_KEY must be set to at least 16 characters when "
            "INTERNAL_FRAME_PROCESS_ENABLED=true."
        )
