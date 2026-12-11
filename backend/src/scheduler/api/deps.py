"""Request-scoped dependencies shared by API routers."""

from __future__ import annotations

from fastapi import Request
from sqlalchemy.orm import Session

from scheduler.api.errors import DomainError
from scheduler.services.actor import ActorContext


def get_session(request: Request) -> Session:
    """Return the session whose transaction is committed by request middleware."""
    session = getattr(request.state, "db_session", None)
    if not isinstance(session, Session):
        raise RuntimeError("Database session middleware is not installed")
    return session


def get_actor(request: Request) -> ActorContext:
    """Require actor resolution from the auth layer before a route can mutate data."""
    actor = getattr(request.state, "actor", None)
    if not isinstance(actor, ActorContext):
        raise DomainError("AUTH_REQUIRED", "Authentication is required.", 401)
    return actor
