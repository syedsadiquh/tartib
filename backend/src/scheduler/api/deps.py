"""Request-scoped dependencies shared by API routers."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from scheduler.api.errors import DomainError, Forbidden
from scheduler.auth import sessions
from scheduler.constants import (
    CSRF_HEADER_NAME,
    CSRF_HEADER_VALUE,
    SAFE_METHODS,
    SESSION_COOKIE_NAME,
)
from scheduler.services.actor import ActorContext


def get_session(request: Request) -> Session:
    """Return the session whose transaction is committed by request middleware."""
    session = getattr(request.state, "db_session", None)
    if not isinstance(session, Session):
        raise RuntimeError("Database session middleware is not installed")
    return session


def get_actor(request: Request) -> ActorContext:
    """Resolve the caller: a ``sid`` session cookie now, agent tokens in BE-21.

    A cookie-authenticated non-GET request must also carry ``X-Requested-With: tartib``;
    SameSite=Lax alone does not stop a cross-site form POST (04-backend-api §0.2).
    """
    actor = getattr(request.state, "actor", None)
    if isinstance(actor, ActorContext):
        return actor

    token = request.cookies.get(SESSION_COOKIE_NAME)
    if token:
        session = get_session(request)
        try:
            row = sessions.resolve(session, token)
        except sessions.SessionTokenError as exc:
            raise DomainError("AUTH_NOT_CONFIGURED", str(exc), 500) from exc
        if row is not None:
            if (
                request.method not in SAFE_METHODS
                and request.headers.get(CSRF_HEADER_NAME) != CSRF_HEADER_VALUE
            ):
                raise Forbidden(
                    "CSRF",
                    f"Cookie sessions must send {CSRF_HEADER_NAME}: {CSRF_HEADER_VALUE}.",
                )
            resolved = ActorContext("user")
            request.state.actor = resolved
            request.state.auth_session_id = row.id
            return resolved

    raise DomainError("AUTH_REQUIRED", "Authentication is required.", 401)
