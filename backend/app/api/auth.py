"""Session-bound bearer authentication and authorization dependencies.

See docs/session-auth-contract.md. Credentials are opaque bearer tokens sent as
``Authorization: Bearer <token>``. Each credential is bound to one session and
one role (``owner`` = mobile user, ``viewer`` = dashboard read-only).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import get_session_registry
from app.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.schemas.sessions import CredentialRole
from app.services.sessions.registry import Principal, SessionRegistry

_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="SessionBearer",
    description="Session-bound credential from POST /api/v1/sessions or a viewer grant.",
)

BearerCredentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


def _authenticate(request: Request, registry: SessionRegistry) -> Principal:
    # Read the raw header: HTTPBearer(auto_error=False) maps a malformed or
    # non-Bearer header to None, which must not be confused with "absent".
    header = request.headers.get("authorization")
    if header is None:
        raise UnauthorizedError("A session credential is required.")
    scheme, _, token = header.strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise UnauthorizedError("Session credential is not valid.")
    return registry.authenticate(token.strip())


def require_principal(
    request: Request,
    _: BearerCredentials,
    registry: Annotated[SessionRegistry, Depends(get_session_registry)],
) -> Principal:
    """Always requires a valid credential (new session-management routes)."""
    return _authenticate(request, registry)


def optional_principal_for_legacy(
    request: Request,
    _: BearerCredentials,
    registry: Annotated[SessionRegistry, Depends(get_session_registry)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Principal | None:
    """Existing v0.1 routes.

    ``enforced`` mode: a valid credential is required.
    ``legacy`` mode (development/test only): a missing credential is tolerated,
    but a supplied credential is still fully validated and enforced.
    """
    if (
        "authorization" not in request.headers
        and settings.session_auth_mode == "legacy"
        and settings.legacy_auth_allowed
    ):
        return None
    return _authenticate(request, registry)


def authorize_session(
    principal: Principal | None,
    session_id: UUID,
    allowed_roles: Iterable[CredentialRole],
) -> None:
    """Enforce session binding and role. ``None`` means legacy unauthenticated access."""
    if principal is None:
        return
    if principal.session_id != session_id:
        raise ForbiddenError("Credential is not authorized for this session.")
    if principal.role not in set(allowed_roles):
        raise ForbiddenError(
            f"Role '{principal.role}' is not permitted for this operation."
        )


PrincipalDep = Annotated[Principal, Depends(require_principal)]
LegacyPrincipalDep = Annotated[Principal | None, Depends(optional_principal_for_legacy)]
