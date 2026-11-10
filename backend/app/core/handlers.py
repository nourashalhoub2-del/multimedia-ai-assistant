"""Centralized exception handlers."""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    FrameRejectedError,
    ServiceUnavailableError,
    TooManyRequestsError,
    UnauthorizedError,
    UnsupportedLanguageError,
)
from app.core.log_redaction import redact_path
from app.schemas.errors import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


def register_exception_handlers(app: FastAPI, *, log_tracebacks: bool = False) -> None:
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            ErrorDetail(
                loc=list(err.get("loc", [])),
                msg=str(err.get("msg", "")),
                type=str(err.get("type", "")) if err.get("type") else None,
            )
            for err in exc.errors()
        ]
        body = ErrorResponse(
            error="validation_error",
            message="Request validation failed",
            details=details,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=body.model_dump(),
        )

    @app.exception_handler(UnsupportedLanguageError)
    async def unsupported_language_handler(
        request: Request, exc: UnsupportedLanguageError
    ) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=body.model_dump(),
        )

    @app.exception_handler(ServiceUnavailableError)
    async def service_unavailable_handler(
        request: Request, exc: ServiceUnavailableError
    ) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        retry = getattr(exc, "retry_after_seconds", None)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=body.model_dump(),
            headers={"Retry-After": str(retry)} if retry else None,
        )

    @app.exception_handler(FrameRejectedError)
    async def frame_rejected_handler(
        request: Request, exc: FrameRejectedError
    ) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        return JSONResponse(status_code=exc.status_code, content=body.model_dump())

    @app.exception_handler(UnauthorizedError)
    async def unauthorized_handler(
        request: Request, exc: UnauthorizedError
    ) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content=body.model_dump(),
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(ForbiddenError)
    async def forbidden_handler(request: Request, exc: ForbiddenError) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content=body.model_dump(),
        )

    @app.exception_handler(ConflictError)
    async def conflict_handler(request: Request, exc: ConflictError) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=body.model_dump(),
        )

    @app.exception_handler(TooManyRequestsError)
    async def too_many_requests_handler(
        request: Request, exc: TooManyRequestsError
    ) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content=body.model_dump(),
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        body = ErrorResponse(error=exc.error, message=exc.message)
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content=body.model_dump(),
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        # Type and redacted path only: exception messages can contain user content.
        logger.error(
            "unhandled error: %s on %s %s",
            type(exc).__name__,
            request.method,
            redact_path(request.url.path),
            # Server-side only, development only: the traceback may contain
            # exception text. Clients always get the generic body below.
            exc_info=exc if log_tracebacks else None,
        )
        body = ErrorResponse(
            error="internal_error",
            message="An unexpected error occurred",
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=body.model_dump(),
        )
