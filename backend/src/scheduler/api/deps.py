"""Request-scoped dependencies shared by API routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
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
    """Resolve the caller: a ``sid`` session cookie, or an agent bearer token (BE-21).

    A cookie-authenticated non-GET request must also carry ``X-Requested-With: tartib``;
    SameSite=Lax alone does not stop a cross-site form POST (04-backend-api §0.2). An agent
    token authenticates with ``Authorization: Bearer ***`` and never carries a cookie, so the
    cookie check stays exactly as it was.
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

    bearer = _bearer(request)
    if bearer is not None:
        resolved_agent = _agent_actor(request, bearer)
        request.state.actor = resolved_agent
        return resolved_agent

    raise DomainError("AUTH_REQUIRED", "Authentication is required.", 401)


def _bearer(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    value = header[len("bearer ") :].strip()
    return value or None


def _agent_actor(request: Request, token: str) -> ActorContext:
    """Authenticate one agent request, mapping its refusals onto the error envelope."""
    from scheduler.services import agents as agents_service

    try:
        session = get_session(request)
        actor = agents_service.authenticate(
            session, token, method=request.method, path=request.url.path
        )
        if request.method in SAFE_METHODS:
            # A:read — a token without `read` may not read anything, whatever the route.
            agents_service.require_scope(actor, session, "read")
        return actor
    except agents_service.AgentError as exc:
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
        raise DomainError(exc.code, exc.message, exc.status, exc.details, headers=headers) from exc


def require_scope(scope: str):
    """Dependency factory: the caller must hold ``scope`` (the owner holds every scope)."""

    def dependency(
        actor: Annotated[ActorContext, Depends(get_actor)],
        session: Annotated[Session, Depends(get_session)],
    ) -> ActorContext:
        from scheduler.services import agents as agents_service

        try:
            agents_service.require_scope(actor, session, scope)
        except agents_service.AgentError as exc:
            raise DomainError(exc.code, exc.message, exc.status, exc.details) from exc
        return actor

    return dependency
