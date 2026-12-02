"""GET /api/v1/sessions/{session_id}/observations — full-session visual-memory search.

Owner or viewer of THIS session only. Returns derived evidence (labels, boxes,
OCR text, provenance); never images. Filters: repeated ``label``, ``text``
(substring), ``since`` (inclusive) / ``until`` (exclusive) RFC 3339 times,
``order`` (desc|asc), ``limit`` (1-100), opaque ``cursor`` from the previous page.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.auth import PrincipalDep, authorize_session
from app.api.deps import (
    get_frame_ingestion_optional,
    get_semantic_search_rate_limiter,
    get_visual_memory,
)
from app.config import get_settings
from app.core.exceptions import FrameRejectedError, ServiceUnavailableError, TooManyRequestsError
from app.schemas.errors import ErrorResponse
from app.schemas.evidence import AnalysisRun, FrameEvidence, ObjectDetection, OcrLine
from app.services.memory.query import InvalidCursor, InvalidQuery, ObservationQuery
from app.services.memory.visual_memory import VisualMemory
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.questions import history_trace
from app.services.vision.ocr_noise import incidental_ocr_noise

router = APIRouter(tags=["observations"])
logger = logging.getLogger(__name__)


class Observation(BaseModel):
    observation_id: UUID
    captured_at: datetime
    detections: list[ObjectDetection] = Field(default_factory=list)
    ocr_lines: list[OcrLine] = Field(default_factory=list)
    has_stored_image: bool = False
    quality_score: float | None = None
    quality_issues: list[str] = Field(default_factory=list)
    enhancement: str | None = None
    detection: AnalysisRun | None = None
    ocr: AnalysisRun | None = None
    processed_width: int | None = None
    processed_height: int | None = None

    @classmethod
    def from_evidence(cls, ev: FrameEvidence) -> "Observation":
        p = ev.provenance
        return cls(
            observation_id=ev.frame_id,
            captured_at=ev.captured_at,
            detections=list(ev.detections),
            ocr_lines=[line for line in ev.ocr_lines if not incidental_ocr_noise(line.text)],
            quality_score=ev.quality_score,
            quality_issues=list(p.quality_issues) if p else [],
            enhancement=p.enhancement if p else None,
            detection=p.detection if p else None,
            ocr=p.ocr if p else None,
            processed_width=p.processed_width if p else None,
            processed_height=p.processed_height if p else None,
        )


class ObservationsResponse(BaseModel):
    session_id: UUID
    observations: list[Observation]
    next_cursor: str | None = None


class ReadTextResponse(BaseModel):
    session_id: UUID
    observation_id: UUID | None = None
    captured_at: datetime | None = None
    ocr_lines: list[OcrLine] = Field(default_factory=list)
    refreshed: bool = False
    processed_at: datetime | None = None
    reason_code: str | None = None


class AppearanceResponse(BaseModel):
    session_id: UUID
    observation_id: UUID
    captured_at: datetime
    primary_color: str
    secondary_color: str | None = None
    brightness: str
    mixed: bool


class SemanticSearchRequest(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    limit: int = Field(default=12, ge=1, le=20)


class SemanticSearchMatch(BaseModel):
    observation_id: UUID
    captured_at: datetime
    objects: list[str]
    text: list[str]
    similarity: float = Field(ge=0.0, le=1.0, description="Positive cosine similarity; not confidence.")


class SemanticSearchResponse(BaseModel):
    session_id: UUID
    matches: list[SemanticSearchMatch]


@router.get(
    "/sessions/{session_id}/observations",
    response_model=ObservationsResponse,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Search this session's visual memory (derived evidence only)",
)
def list_observations(
    session_id: UUID,
    principal: PrincipalDep,
    memory: Annotated[VisualMemory, Depends(get_visual_memory)],
    ingestion: Annotated[object | None, Depends(get_frame_ingestion_optional)] = None,
    current: bool = False,
    stored_images_only: bool = False,
    label: Annotated[list[str] | None, Query(max_length=64)] = None,
    text: Annotated[str | None, Query(max_length=100)] = None,
    since: datetime | None = None,
    until: datetime | None = None,
    order: Literal["desc", "asc"] = "desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> ObservationsResponse:
    authorize_session(principal, session_id, ("owner", "viewer"))
    if current:
        if stored_images_only or label or text or since or until or cursor or order != "desc":
            raise FrameRejectedError("Current observations cannot use history filters.", status_code=422, error="invalid_query")
        frames = ingestion.current_observations(session_id) if ingestion is not None else []
        history_trace.frames("dashboard_current_observations", frames[:limit], session_id=session_id)
        return ObservationsResponse(session_id=session_id,
            observations=[Observation.from_evidence(e) for e in frames[:limit]])
    try:
        query = ObservationQuery(
            labels=tuple(label or ()), text=text, since=since, until=until,
            order=order, limit=limit, cursor=cursor, stored_images_only=stored_images_only,
        )
    except (InvalidCursor, InvalidQuery) as exc:
        raise FrameRejectedError(str(exc), status_code=422, error="invalid_query") from exc
    if stored_images_only and not get_settings().private_image_storage_enabled:
        return ObservationsResponse(session_id=session_id, observations=[])
    page = memory.query(session_id, query)
    history_trace.frames("dashboard_observations", page.observations, session_id=session_id,
        labels=list(query.labels), since=query.since, until=query.until, limit=query.limit)
    return ObservationsResponse(
        session_id=session_id,
        observations=[Observation.from_evidence(e).model_copy(update={
            "has_stored_image": get_settings().private_image_storage_enabled and e.frame_id in page.stored_image_ids
        }) for e in page.observations],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/sessions/{session_id}/read-text",
    response_model=ReadTextResponse,
    summary="Read all text in the newest session frame",
)
def read_latest_text(
    session_id: UUID,
    principal: PrincipalDep,
    ingestion: Annotated[object | None, Depends(get_frame_ingestion_optional)],
) -> ReadTextResponse:
    authorize_session(principal, session_id, ("owner",))
    if ingestion is None:
        raise ServiceUnavailableError("Frame analysis is unavailable.", error="frame_analysis_unavailable")
    started = time.perf_counter()
    outcome = ingestion.read_latest_text(session_id, max_age_seconds=3.0)
    # Diagnostics only: outcome, counts and timings; never the text itself.
    age = (None if outcome.captured_at is None
           else round((datetime.now(timezone.utc) - outcome.captured_at).total_seconds() * 1000))
    logger.warning("read_text_result reason=%s lines=%d refreshed=%s frame_age_ms=%s elapsed_ms=%d",
                   outcome.reason_code or "ok", len(outcome.lines), outcome.refreshed, age,
                   round((time.perf_counter() - started) * 1000))
    return ReadTextResponse(
        session_id=session_id,
        observation_id=outcome.frame_id,
        captured_at=outcome.captured_at,
        ocr_lines=list(outcome.lines),
        refreshed=outcome.refreshed,
        processed_at=outcome.processed_at,
        reason_code=outcome.reason_code,
    )


@router.get(
    "/sessions/{session_id}/appearance",
    response_model=AppearanceResponse,
    summary="Analyze central colour and brightness in the newest frame",
)
def latest_appearance(
    session_id: UUID,
    principal: PrincipalDep,
    ingestion: Annotated[object | None, Depends(get_frame_ingestion_optional)],
) -> AppearanceResponse:
    authorize_session(principal, session_id, ("owner",))
    if ingestion is None:
        raise ServiceUnavailableError("Frame analysis is unavailable.", error="frame_analysis_unavailable")
    result = ingestion.analyze_latest_appearance(session_id)
    if result is None:
        raise ServiceUnavailableError("The newest frame is unavailable.", error="newest_frame_unavailable")
    frame_id, captured_at, appearance = result
    return AppearanceResponse(
        session_id=session_id,
        observation_id=frame_id,
        captured_at=captured_at,
        primary_color=appearance.primary_color,
        secondary_color=appearance.secondary_color,
        brightness=appearance.brightness,
        mixed=appearance.mixed,
    )


@router.post(
    "/sessions/{session_id}/semantic-search",
    response_model=SemanticSearchResponse,
    summary="Find this session's frames by text-to-image similarity",
)
def semantic_search(
    session_id: UUID,
    body: SemanticSearchRequest,
    principal: PrincipalDep,
    ingestion: Annotated[object | None, Depends(get_frame_ingestion_optional)],
    limiter: Annotated[SlidingWindowRateLimiter, Depends(get_semantic_search_rate_limiter)],
) -> SemanticSearchResponse:
    authorize_session(principal, session_id, ("owner", "viewer"))
    decision = limiter.check(f"{session_id}:{principal.role}")
    if not decision.allowed:
        raise TooManyRequestsError(
            "Semantic search rate limit exceeded.",
            retry_after_seconds=decision.retry_after_seconds,
            error="semantic_search_rate_limited",
        )
    if ingestion is None:
        raise ServiceUnavailableError("Semantic search is unavailable.", error="semantic_search_unavailable")
    try:
        hits = ingestion.search_by_meaning(session_id, body.text, limit=body.limit)
    except (RuntimeError, ValueError) as exc:
        raise ServiceUnavailableError("Semantic search is unavailable.", error="semantic_search_unavailable") from exc
    return SemanticSearchResponse(
        session_id=session_id,
        matches=[
            SemanticSearchMatch(
                observation_id=hit.evidence.frame_id,
                captured_at=hit.evidence.captured_at,
                objects=[item.label for item in hit.evidence.detections],
                text=[line.text for line in hit.evidence.ocr_lines],
                similarity=hit.similarity,
            )
            for hit in hits
        ],
    )
