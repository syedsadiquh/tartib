"""Prayer day, week and completion endpoints (BE-12)."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.clock import now
from scheduler.constants import API_PREFIX
from scheduler.schemas.prayers import (
    PrayerActionOut,
    PrayerDayOut,
    PrayerMoveIn,
    PrayerPrayedIn,
    PrayerWeekOut,
)
from scheduler.services import prayers as prayers_service
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings

router = APIRouter(prefix=f"{API_PREFIX}/prayers", tags=["prayers"])


def _validation_error(error: prayers_service.PrayerValidationError) -> DomainError:
    return DomainError(error.code, error.message, error.status, error.details)


def _times_error(error: prayers_service.PrayerTimesReadError) -> DomainError:
    return DomainError(error.code, str(error), error.status, {})


@router.get(
    "",
    response_model=PrayerDayOut,
    summary="List prayers for a day",
    description=(
        "Returns the enabled prayers for the local date, their preferred anchors, validity "
        "windows, active blocks, qada state and AlAdhan drift report. Missing prayer location "
        "is returned as a day flag while fixed-time prayers remain available."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The date is invalid."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        502: {"model": ErrorEnvelope, "description": "Prayer times could not be validated."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def list_prayers(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    requested_date: Annotated[date | None, Query(alias="date")] = None,
) -> PrayerDayOut:
    del actor
    settings = get_settings(session)
    day = requested_date or now().astimezone(ZoneInfo(settings.general.timezone)).date()
    try:
        return prayers_service.list_day(session, day)
    except prayers_service.PrayerTimesReadError as exc:
        raise _times_error(exc) from exc


@router.get(
    "/week",
    response_model=PrayerWeekOut,
    summary="List prayers for a week",
    description="Returns seven compact local-day prayer reports starting at `from` (or today).",
    responses={
        400: {"model": ErrorEnvelope, "description": "The start date is invalid."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        502: {"model": ErrorEnvelope, "description": "Prayer times could not be validated."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def list_prayer_week(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    from_date: Annotated[date | None, Query(alias="from")] = None,
) -> PrayerWeekOut:
    del actor
    settings = get_settings(session)
    start = from_date or now().astimezone(ZoneInfo(settings.general.timezone)).date()
    try:
        return PrayerWeekOut(days=prayers_service.list_week(session, start))
    except prayers_service.PrayerTimesReadError as exc:
        raise _times_error(exc) from exc


@router.post(
    "/{prayer_id}/prayed",
    response_model=PrayerActionOut,
    summary="Mark a prayer as prayed",
    description=(
        "Marks the prayer done at the supplied timezone-aware instant (defaults to now), "
        "releases the remaining block from its next grid boundary, records an undo action and "
        "queues a replan. If its event is already in Google Calendar, the shared writer updates "
        "that event before the database change commits."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The timestamp must include a timezone."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No prayer has this id."},
        409: {"model": ErrorEnvelope, "description": "The prayer is already complete."},
        422: {"model": ErrorEnvelope, "description": "The supplied prayer time is in the future."},
        502: {"model": ErrorEnvelope, "description": "The prayer event could not be updated."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def mark_prayed(
    prayer_id: UUID,
    payload: PrayerPrayedIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PrayerActionOut:
    try:
        result = prayers_service.prayed(actor, session, prayer_id, payload.at)
    except prayers_service.PrayerValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("PRAYER_NOT_FOUND", f"Prayer {prayer_id} does not exist.", 404)
    prayer, undo_out = result
    return PrayerActionOut(prayer=prayers_service.to_prayer_out(session, prayer), undo=undo_out)


@router.post(
    "/{prayer_id}/move",
    response_model=PrayerActionOut,
    summary="Move and complete a qada prayer",
    description=(
        "Moves a pending qada block earlier, pins it as user-owned and marks it prayed. The "
        "shared calendar writer updates its event before the database change commits. The action "
        "is undoable and queues a replan."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The start must include a timezone."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No prayer has this id."},
        409: {"model": ErrorEnvelope, "description": "The prayer is not a movable qada."},
        422: {
            "model": ErrorEnvelope,
            "description": "The new start must be earlier and cannot be in the future.",
        },
        502: {"model": ErrorEnvelope, "description": "The qada event could not be updated."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def move_qada(
    prayer_id: UUID,
    payload: PrayerMoveIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PrayerActionOut:
    try:
        result = prayers_service.move_and_pray(actor, session, prayer_id, payload.start)
    except prayers_service.PrayerValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("PRAYER_NOT_FOUND", f"Prayer {prayer_id} does not exist.", 404)
    prayer, undo_out = result
    return PrayerActionOut(prayer=prayers_service.to_prayer_out(session, prayer), undo=undo_out)
