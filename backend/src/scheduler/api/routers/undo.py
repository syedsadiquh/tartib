"""Undo endpoint for reversing a recent, reversible mutation."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.undo import UndoResult
from scheduler.services.actor import ActorContext
from scheduler.services.undo import UndoError, apply

router = APIRouter(prefix=f"{API_PREFIX}/undo", tags=["undo"])


@router.post(
    "/{token}",
    summary="Undo a recent mutation",
    description=(
        "Only the same actor that created the stored inverse operation can apply it, once, "
        "and only during its 15-second validity window. A successful undo queues a replan. "
        "An optional Idempotency-Key replays the original JSON result for 48 hours."
    ),
    response_model=UndoResult,
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "The action belongs to another actor."},
        404: {"model": ErrorEnvelope, "description": "The undo token does not exist."},
        409: {"model": ErrorEnvelope, "description": "The token was used or cannot be applied."},
        410: {"model": ErrorEnvelope, "description": "The undo window has expired."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def undo_action(
    token: str,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> UndoResult:
    """Apply a single server-stored inverse action."""
    try:
        apply(actor, session, token)
    except UndoError as exc:
        raise DomainError(exc.code, exc.message, exc.status) from exc
    return UndoResult(undone=True)
