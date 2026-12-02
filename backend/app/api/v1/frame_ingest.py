"""POST /api/v1/sessions/{session_id}/frames — controlled frame ingestion (D12-B).

MOUNTED ONLY when FRAME_INGESTION_ENABLED=true (development/test only, enforced
session auth only). See docs/frame-ingestion-contract.md.

Request:
  * ``Authorization: Bearer <owner credential>`` for this session;
  * body: the raw image bytes (no multipart, no base64);
  * ``Content-Type``: image/jpeg | image/png | image/webp;
  * ``X-Captured-At``: RFC 3339 UTC capture time (e.g. 2026-11-10T10:00:00Z);
  * optional ``X-Request-ID``: 1-64 chars [A-Za-z0-9._-], echoed back.

The body is read in chunks and abandoned as soon as it exceeds FRAME_MAX_BYTES,
so an oversized upload is never fully buffered. Bytes are never logged,
persisted or returned.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from starlette.concurrency import run_in_threadpool

from app.api.auth import PrincipalDep, authorize_session
from app.api.deps import get_frame_ingestion
from app.config import Settings, get_settings
from app.core.exceptions import FrameRejectedError
from app.schemas.errors import ErrorResponse
from app.schemas.frame_ingest import FrameIngestResponse
from app.services.vision.image_validation import ImageValidationError
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.providers import InvalidProviderOutput

router = APIRouter(tags=["frames"])

_ALLOWED_TYPES = frozenset({"image/jpeg", "image/jpg", "image/png", "image/webp"})
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_STATUS_FOR_REASON = {"too_large": 413, "unsupported_format": 415, "mime_mismatch": 415}

Ingestion = Annotated[FrameIngestionService, Depends(get_frame_ingestion)]


def _request_id(request: Request) -> str:
    supplied = request.headers.get("x-request-id")
    if supplied is not None and _REQUEST_ID.match(supplied):
        return supplied
    return str(uuid4())


def _parse_captured_at(value: str | None) -> datetime:
    if not value:
        raise FrameRejectedError("X-Captured-At header is required.", status_code=422, error="captured_at_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise FrameRejectedError("X-Captured-At is not an RFC 3339 timestamp.", status_code=422,
                                 error="captured_at_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise FrameRejectedError("X-Captured-At must include a UTC offset.", status_code=422,
                                 error="captured_at_invalid")
    return parsed


async def _read_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None:
        try:
            if int(declared) > limit:
                raise FrameRejectedError("Frame exceeds the maximum size.", status_code=413, error="frame_too_large")
        except ValueError as exc:
            raise FrameRejectedError("Invalid Content-Length.", status_code=400, error="bad_request") from exc
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise FrameRejectedError("Frame exceeds the maximum size.", status_code=413, error="frame_too_large")
        chunks.append(chunk)
    if size == 0:
        raise FrameRejectedError("Frame body is empty.", status_code=422, error="frame_empty")
    return b"".join(chunks)


@router.post(
    "/sessions/{session_id}/frames",
    response_model=FrameIngestResponse,
    responses={
        401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 409: {"model": ErrorResponse},
        413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}, 422: {"model": ErrorResponse},
        429: {"model": ErrorResponse}, 503: {"model": ErrorResponse},
    },
    summary="Submit one consented camera frame for analysis (dev/test only, disabled by default)",
)
async def ingest_frame(
    session_id: UUID,
    request: Request,
    response: Response,
    principal: PrincipalDep,
    service: Ingestion,
    settings: Annotated[Settings, Depends(get_settings)],
) -> FrameIngestResponse:
    request_id = _request_id(request)
    response.headers["X-Request-ID"] = request_id
    authorize_session(principal, session_id, ("owner",))

    content_type = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if content_type not in _ALLOWED_TYPES:
        raise FrameRejectedError("Content-Type must be image/jpeg, image/png or image/webp.",
                                 status_code=415, error="unsupported_media_type")
    captured_at = _parse_captured_at(request.headers.get("x-captured-at"))
    body = await _read_body(request, settings.frame_max_bytes)

    try:
        outcome = await run_in_threadpool(
            service.ingest,
            session_id=session_id,
            image_bytes=body,
            content_type=content_type,
            captured_at=captured_at,
        )
    except ImageValidationError as exc:
        raise FrameRejectedError(str(exc), status_code=_STATUS_FOR_REASON.get(exc.reason, 422),
                                 error=f"frame_{exc.reason}") from exc
    except InvalidProviderOutput as exc:
        raise FrameRejectedError("Frame could not be decoded consistently.", status_code=422,
                                 error="frame_corrupt") from exc
    finally:
        del body
    return FrameIngestResponse.from_outcome(outcome, session_id=session_id, request_id=request_id)
