"""Question submission endpoint (docs/api-contract.md §4.2)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.auth import LegacyPrincipalDep, authorize_session
from app.api.deps import get_question_service
from app.schemas.questions import QuestionCreate, QuestionResponse
from app.services.questions.question_service import QuestionService

router = APIRouter(tags=["questions"])


@router.post(
    "/questions",
    response_model=QuestionResponse,
    summary="Submit a user question for grounded answering",
)
def post_question(
    body: QuestionCreate,
    principal: LegacyPrincipalDep,
    service: Annotated[QuestionService, Depends(get_question_service)] = ...,
) -> QuestionResponse:
    authorize_session(principal, body.session_id, ("owner",))
    return service.answer_question(body)
