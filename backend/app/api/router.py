"""API router aggregation."""

from fastapi import APIRouter

from app.api.v1 import capabilities, frames, health, history, images, livekit, observations, questions, sessions

api_router = APIRouter()
api_router.include_router(health.router, prefix="/v1")
api_router.include_router(capabilities.router, prefix="/v1")
api_router.include_router(sessions.router, prefix="/v1")
api_router.include_router(questions.router, prefix="/v1")
api_router.include_router(frames.router, prefix="/v1")
api_router.include_router(history.router, prefix="/v1")
api_router.include_router(observations.router, prefix="/v1")
api_router.include_router(images.router, prefix="/v1")
api_router.include_router(livekit.router, prefix="/v1")
