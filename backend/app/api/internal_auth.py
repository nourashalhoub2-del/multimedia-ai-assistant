"""Internal worker authentication (Task 26 — ``X-Internal-Api-Key``)."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError

INTERNAL_API_KEY_HEADER = "x-internal-api-key"


def verify_internal_api_key(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Require a configured internal API key; constant-time compare."""
    expected = settings.internal_api_key.strip()
    if not expected:
        raise UnauthorizedError("Internal frame processing is not configured.", error="unauthorized")
    provided = request.headers.get(INTERNAL_API_KEY_HEADER, "")
    if not provided or not secrets.compare_digest(provided, expected):
        raise UnauthorizedError("Internal API credential is not valid.", error="unauthorized")
