"""Session-authorized anonymized JPEG reads; deletion remains owner-only."""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.api.auth import PrincipalDep, authorize_session
from app.config import get_settings
from app.core.exceptions import FrameRejectedError, ServiceUnavailableError

router = APIRouter(tags=["private images"])


def get_private_images(request: Request):
    images = getattr(request.app.state, "private_images", None)
    if images is None:
        raise ServiceUnavailableError("Private image storage requires PostgreSQL")
    return images


@router.get("/sessions/{session_id}/observations/{observation_id}/image")
def read_image(session_id: UUID, observation_id: UUID, principal: PrincipalDep, request: Request, captured_at: datetime | None = None):
    authorize_session(principal, session_id, ("owner", "viewer"))
    if not get_settings().private_image_storage_enabled:
        raise FrameRejectedError("Image unavailable", status_code=404, error="image_unavailable")
    payload = get_private_images(request).read(session_id, observation_id, captured_at)
    if payload is None:
        raise FrameRejectedError("Image unavailable", status_code=404, error="image_unavailable")
    return Response(payload, media_type="image/jpeg", headers={
        "Cache-Control": "no-store, private", "Pragma": "no-cache",
        "X-Content-Type-Options": "nosniff", "Content-Disposition": "inline"})


@router.delete("/sessions/{session_id}/observations/{observation_id}/image", status_code=204)
def delete_image(session_id: UUID, observation_id: UUID, principal: PrincipalDep, request: Request):
    authorize_session(principal, session_id, ("owner",))
    get_private_images(request).delete(session_id, observation_id)
    return Response(status_code=204)
