"""POST /api/v1/frames/process — internal worker frame ingest (Task 26)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from app.api.internal_auth import verify_internal_api_key
from app.api.deps import get_frame_ingestion
from app.config import Settings, get_settings
from app.core.exceptions import FrameRejectedError
from app.schemas.errors import ErrorResponse
from app.schemas.internal_frame_process import (
    InternalFrameProcessRequest,
    InternalFrameProcessResponse,
    decode_internal_frame_image,
)
from app.services.vision.image_validation import ImageValidationError
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.providers import InvalidProviderOutput

router = APIRouter(tags=["frames"])


@router.post(
    "/frames/process",
    response_model=InternalFrameProcessResponse,
    dependencies=[Depends(verify_internal_api_key)],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        415: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Process a consented session frame (internal worker credential only)",
)
async def process_frame_internal(
    body: InternalFrameProcessRequest,
    service: Annotated[FrameIngestionService, Depends(get_frame_ingestion)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> InternalFrameProcessResponse:
    try:
        image_bytes = decode_internal_frame_image(body.image_base64, max_bytes=settings.frame_max_bytes)
    except ValueError as exc:
        message = str(exc)
        if "maximum size" in message:
            raise FrameRejectedError("Frame exceeds the maximum size.", status_code=413, error="frame_too_large") from exc
        raise FrameRejectedError(message, status_code=422, error="invalid_image_base64") from exc

    declared = body.content_type
    if declared == "image/jpeg":
        declared = "image/jpg"

    try:
        outcome = await run_in_threadpool(
            service.ingest,
            session_id=body.session_id,
            image_bytes=image_bytes,
            content_type=declared,
            captured_at=body.captured_at,
        )
    except ImageValidationError as exc:
        status_map = {
            "too_large": 413,
            "unsupported_format": 415,
            "mime_mismatch": 415,
        }
        raise FrameRejectedError(
            str(exc),
            status_code=status_map.get(exc.reason, 422),
            error=f"frame_{exc.reason}",
        ) from exc
    except InvalidProviderOutput as exc:
        raise FrameRejectedError(
            "Frame could not be decoded consistently.",
            status_code=422,
            error="frame_corrupt",
        ) from exc
    finally:
        del image_bytes

    return InternalFrameProcessResponse(
        frame_id=outcome.frame_id,
        session_id=body.session_id,
        status=outcome.status,
        stored=outcome.stored,
        evidence=outcome.evidence,
    )
