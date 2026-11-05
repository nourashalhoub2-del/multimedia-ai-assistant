"""API router aggregation."""

from fastapi import APIRouter

from app.api.v1 import frames, health, history, livekit, questions

api_router = APIRouter()
api_router.include_router(health.router, prefix="/v1")
api_router.include_router(questions.router, prefix="/v1")
api_router.include_router(frames.router, prefix="/v1")
api_router.include_router(history.router, prefix="/v1")
api_router.include_router(livekit.router, prefix="/v1")
