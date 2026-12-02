"""Application-level exceptions."""


class AppError(Exception):
    """Base error for domain failures (used in later milestones)."""

    def __init__(self, message: str, *, error: str = "app_error") -> None:
        self.message = message
        self.error = error
        super().__init__(message)


class UnsupportedLanguageError(Exception):
    """Requested language is not supported by the active VLM (contract §1.4 → 422)."""

    def __init__(self, message: str) -> None:
        self.message = message
        self.error = "unsupported_language"
        super().__init__(message)


class UnauthorizedError(Exception):
    """Missing, malformed, unknown, expired or revoked credential (→ 401)."""

    def __init__(self, message: str, *, error: str = "unauthorized") -> None:
        self.message = message
        self.error = error
        super().__init__(message)


class ForbiddenError(Exception):
    """Authenticated, but not permitted for this session/role/consent (→ 403)."""

    def __init__(self, message: str, *, error: str = "forbidden") -> None:
        self.message = message
        self.error = error
        super().__init__(message)


class ConflictError(Exception):
    """Request conflicts with current session state (→ 409)."""

    def __init__(self, message: str, *, error: str = "conflict") -> None:
        self.message = message
        self.error = error
        super().__init__(message)


class TooManyRequestsError(Exception):
    """Rate limit exceeded (→ 429 with Retry-After)."""

    def __init__(
        self, message: str, *, retry_after_seconds: int, error: str = "rate_limited"
    ) -> None:
        self.message = message
        self.error = error
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


class ServiceUnavailableError(Exception):
    """Dependency not configured or unavailable (contract §1.5 → 503)."""

    def __init__(
        self,
        message: str,
        *,
        error: str = "service_unavailable",
        retry_after_seconds: int | None = None,
    ) -> None:
        self.message = message
        self.error = error
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)


class FrameRejectedError(Exception):
    """Frame refused at the HTTP boundary (→ ``status_code``: 413/415/422).

    ``error`` is a stable reason code; the message never echoes image content.
    """

    def __init__(self, message: str, *, status_code: int, error: str) -> None:
        self.message = message
        self.error = error
        self.status_code = status_code
        super().__init__(message)
