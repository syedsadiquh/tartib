"""Store short-lived inverse actions and execute only registered handlers."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.models import OWNER_ID, UndoAction
from scheduler.schemas.undo import UndoOut
from scheduler.services.actor import ActorContext
from scheduler.services.jobs import enqueue_replan
from scheduler.services.settings import get_settings

UndoHandler = Callable[[ActorContext, Session, dict[str, Any]], None]
INVERSE_HANDLERS: dict[str, UndoHandler] = {}
UNDO_WINDOW = timedelta(seconds=15)


class UndoError(Exception):
    """Expected undo failure, kept independent from the HTTP transport layer."""

    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def register_handler(service: str, handler: UndoHandler) -> None:
    """Register one trusted inverse operation implementation."""
    if not service or "." not in service:
        raise ValueError("inverse service names must be dotted, for example 'tasks.unprogress'")
    if service in INVERSE_HANDLERS:
        raise ValueError(f"inverse handler already registered for {service!r}")
    INVERSE_HANDLERS[service] = handler


def register(
    actor: ActorContext,
    session: Session,
    kind: str,
    inverse: dict[str, Any],
    label: str,
) -> UndoOut:
    """Persist a cryptographically random, single-use inverse action for 15 seconds."""
    service = inverse.get("service")
    args = inverse.get("args", {})
    if not isinstance(service, str) or service not in INVERSE_HANDLERS:
        raise ValueError("inverse service must name a registered handler")
    if not isinstance(args, dict):
        raise ValueError("inverse args must be an object")
    if not kind.strip() or not label.strip():
        raise ValueError("undo kind and label must not be empty")

    action = UndoAction(
        user_id=OWNER_ID,
        token=secrets.token_urlsafe(16),
        actor=actor.actor,
        kind=kind,
        inverse={"service": service, "args": args},
        label=label,
        expires_at=now() + UNDO_WINDOW,
    )
    session.add(action)
    session.flush()
    return UndoOut(token=action.token, label=action.label, expires_at=action.expires_at)


def apply(actor: ActorContext, session: Session, token: str) -> None:
    """Execute an action only for its original actor, once, before its deadline."""
    action = session.scalar(select(UndoAction).where(UndoAction.token == token).with_for_update())
    if action is None:
        raise UndoError("UNDO_NOT_FOUND", "This undo action was not found.", 404)
    if action.actor != actor.actor:
        raise UndoError("UNDO_ACTOR_MISMATCH", "Only the original actor can undo this action.", 403)
    if action.used_at is not None:
        raise UndoError("UNDO_USED", "This undo action has already been used.", 409)
    if action.expires_at <= now():
        raise UndoError("UNDO_EXPIRED", "This undo action has expired.", 410)

    service = action.inverse.get("service")
    args = action.inverse.get("args", {})
    handler = INVERSE_HANDLERS.get(service) if isinstance(service, str) else None
    if handler is None:
        raise UndoError("UNDO_UNAVAILABLE", "The inverse operation is not available.", 409)
    if not isinstance(args, dict):
        raise UndoError("UNDO_INVALID", "The stored inverse operation is invalid.", 409)

    handler(actor, session, args)
    action.used_at = now()
    settings = get_settings(session)
    enqueue_replan(
        session,
        f"undo:{action.kind}",
        settings.block_rules.replan_debounce_sec,
    )
    session.flush()
