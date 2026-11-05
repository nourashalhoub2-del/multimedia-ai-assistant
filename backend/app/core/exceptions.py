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


class ServiceUnavailableError(Exception):
    """Dependency not configured or unavailable (contract §1.5 → 503)."""

    def __init__(
        self, message: str, *, error: str = "service_unavailable"
    ) -> None:
        self.message = message
        self.error = error
        super().__init__(message)
