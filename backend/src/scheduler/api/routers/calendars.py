"""Calendar discovery, routing flags and the routing table (IN-03, SET-2..4)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope, Forbidden
from scheduler.constants import API_PREFIX
from scheduler.schemas.calendars import (
    CalendarOut,
    CalendarPatchIn,
    DiscoveryOut,
    RoutingRowOut,
)
from scheduler.services import calendars as calendar_service
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/calendars", tags=["calendars"])


def _require_user(actor: ActorContext) -> None:
    if actor.actor != "user":
        raise Forbidden("FORBIDDEN_SCOPE", "Only the user can route calendars.")


def _validation_error(error: calendar_service.CalendarValidationError) -> DomainError:
    return DomainError(error.code, error.message, error.status, error.details)


@router.get(
    "",
    response_model=list[CalendarOut],
    summary="List discovered calendars",
    description=(
        "SET-2: every calendar on the connected Google account with its colour, access role and "
        "the routing flags the owner set. A newly discovered calendar is listed with "
        "`read_meetings` and `writable` both false — discovery never guesses."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may read calendars."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def list_calendars(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> list[CalendarOut]:
    """Return the discovered calendars and their routing flags."""
    _require_user(actor)
    return calendar_service.list_calendars(session)


@router.post(
    "/discover",
    response_model=DiscoveryOut,
    summary="Discover calendars now",
    description=(
        "Upserts every calendar on the connected account and re-resolves the routing names "
        "(SET-2). A newly discovered calendar keeps `read_meetings` and `writable` false — "
        "discovery never guesses which calendar is safe to write. The OAuth callback queues the "
        "same work as a job; this endpoint runs it in the request so the Settings screen can "
        "refresh on demand, including with `FAKE_GOOGLE=1` where no callback can happen."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may discover calendars."},
        502: {"model": ErrorEnvelope, "description": "Google refused the listing."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def discover_calendars(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> DiscoveryOut:
    """Run discovery in this request and report what changed."""
    _require_user(actor)
    try:
        return calendar_service.discover(actor, session)
    except calendar_service.CalendarValidationError as error:
        raise _validation_error(error) from error


@router.get(
    "/routing",
    response_model=list[RoutingRowOut],
    summary="Show the routing table",
    description=(
        "One row per block kind (prayers, qada, habits) and per subject: the calendar it routes "
        "to, or `calendar_id: null` while the name is unresolved (SET-3 leaves capture unrouted "
        "rather than guessing). Edit these through `PATCH /settings/calendars` or the subject "
        "vocabulary."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may read the routing table."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def routing_table(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> list[RoutingRowOut]:
    """Return the routing table rows."""
    _require_user(actor)
    return calendar_service.routing_table(session)


@router.patch(
    "/{calendar_id}",
    response_model=CalendarOut,
    summary="Update a calendar's routing flags",
    description=(
        "SET-2: tick which calendars feed meetings (including read-only work calendars), which "
        "may be written, whether their events count as busy, and whether the calendar is used at "
        "all. `writable` is refused with 422 for a calendar whose Google role is `reader` or "
        "`freeBusyReader`."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "The request body is invalid."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may change calendars."},
        404: {"model": ErrorEnvelope, "description": "The calendar does not exist."},
        422: {
            "model": ErrorEnvelope,
            "description": "The calendar is read-only on the Google account.",
        },
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def patch_calendar(
    calendar_id: UUID,
    payload: CalendarPatchIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> CalendarOut:
    """Update one calendar's routing flags after validating its Google role."""
    _require_user(actor)
    try:
        return calendar_service.patch_calendar(actor, session, calendar_id, payload)
    except calendar_service.CalendarValidationError as exc:
        raise _validation_error(exc) from exc
