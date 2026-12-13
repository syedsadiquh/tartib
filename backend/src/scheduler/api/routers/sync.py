"""On-demand calendar sync (IN-05)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope, Forbidden
from scheduler.constants import API_PREFIX
from scheduler.schemas.sync import SyncIn, SyncOut
from scheduler.services import calendar_sync
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/sync", tags=["sync"])


@router.post(
    "/calendar",
    response_model=SyncOut,
    summary="Sync the calendar now",
    description=(
        "Reads every enabled calendar the app is configured to read or write, incrementally "
        "where a sync token exists and over the planning window otherwise. Meetings become "
        "obstacles, a block the owner moved in Google becomes pinned (CAL-3), a block they "
        "deleted is released, and a stray app event is recorded for review rather than deleted "
        "(IN-05). Any change queues a debounced re-plan (RPL-1). Passing `calendar_id` syncs just "
        "that calendar."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The request body is invalid."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may trigger a sync."},
        404: {"model": ErrorEnvelope, "description": "The calendar does not exist."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def sync_calendar(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    payload: SyncIn | None = None,
) -> SyncOut:
    """Run one inbound sync pass and report what it changed."""
    if actor.actor != "user":
        raise Forbidden("FORBIDDEN_SCOPE", "Only the user can trigger a calendar sync.")
    body = payload or SyncIn()
    if body.calendar_id is not None:
        try:
            summary = calendar_sync.sync_calendar_by_id(actor, session, body.calendar_id)
        except LookupError as exc:
            raise DomainError("CALENDAR_NOT_FOUND", str(exc), 404) from exc
    else:
        summary = calendar_sync.sync_all(actor, session)
    return SyncOut(
        calendars=summary.calendars,
        events=summary.events,
        changed=summary.changed,
        owned=summary.owned,
        orphans=summary.orphans,
        replan_queued=summary.replan_queued,
    )
