"""Habit create, read, list, edit and archive endpoints (BE-10)."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.habits import (
    HabitIn,
    HabitListOut,
    HabitLogIn,
    HabitLogOut,
    HabitOut,
    HabitPatch,
    HabitReactivateIn,
    HabitSkipIn,
    HabitSkipOut,
    HabitSkipPreviewOut,
)
from scheduler.services import habits as habits_service
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/habits", tags=["habits"])

INCLUDABLE = {"active", "ended", "archived"}


def _validation_error(error: habits_service.HabitValidationError) -> DomainError:
    return DomainError(error.code, error.message, error.status, error.details)


@router.post(
    "",
    response_model=HabitOut,
    status_code=201,
    summary="Create a habit",
    description=(
        "Creates a habit from the habit sheet (HAB-1). Unset fields come from the "
        "`habit_defaults` settings: `min_min`, `compressible`, the window and `priority_key`. A "
        "habit whose `min_min` equals `ideal_min` is hard — `compressible` is forced to false "
        "(HAB-2). `weekdays` are ISO "
        "numbers 1..7; `not_before` must be earlier than `not_after` (422 `INVALID_WINDOW`), "
        "`min_min` may not exceed `ideal_min` (422 `MIN_ABOVE_IDEAL`), the priority must be an "
        "enabled vocabulary key (422 `UNKNOWN_VOCAB`) and the calendar must exist (404 "
        "`CALENDAR_NOT_FOUND`). Every create records activity and enqueues a replan."
    ),
    responses={
        201: {
            "description": "The habit is stored with its streak counters and today's occurrence."
        },
        400: {"model": ErrorEnvelope, "description": "The payload failed schema validation."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "The calendar does not exist."},
        422: {"model": ErrorEnvelope, "description": "A habit rule rejected the request."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def create_habit(
    payload: HabitIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> HabitOut:
    """Validate and persist one habit."""
    try:
        return habits_service.create(actor, session, payload)
    except habits_service.HabitValidationError as exc:
        raise _validation_error(exc) from exc


@router.get(
    "",
    response_model=HabitListOut,
    summary="List habits",
    description=(
        "Returns habits grouped into `active`, `ended` and `archived` buckets plus their counts. "
        "`include` is repeatable and selects which buckets to fill; it defaults to `active` only. "
        "Each habit carries its streaks, `skip_warning` (true when one more skip ends it — "
        "HAB-7), `compressions_this_week` and today's occurrence with its block when the planner "
        "placed one."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "An include value was invalid."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def list_habits(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    include: Annotated[
        list[str] | None, Query(description="Repeat for active, ended and archived.")
    ] = None,
) -> HabitListOut:
    """Group habits by state."""
    del actor
    requested = set(include or ["active"])
    unknown = requested - INCLUDABLE
    if unknown:
        raise DomainError(
            "UNKNOWN_INCLUDE",
            "include only takes active, ended or archived.",
            400,
            {"unknown": sorted(unknown)},
        )
    return habits_service.list_habits(session, requested)


@router.get(
    "/{habit_id}",
    response_model=HabitOut,
    summary="Read one habit",
    description=(
        "Returns one habit with its streaks, `skip_warning`, weekly compression count and today's "
        "occurrence. Unlike the list this also returns archived habits, so the history stays "
        "reachable."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such habit exists."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def get_habit(
    habit_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> HabitOut:
    """Return one habit or 404."""
    del actor
    habit = habits_service.get(session, habit_id)
    if habit is None:
        raise DomainError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
    return habit


@router.patch(
    "/{habit_id}",
    response_model=HabitOut,
    summary="Edit a habit",
    description=(
        "Applies only the fields present in the body. The window, the floor and the priority are "
        "re-validated against the merged result, and a habit edited down to its floor becomes hard "
        "and non-compressible (HAB-2, HAB-4). Archived habits are reported as missing."
    ),
    responses={
        200: {"description": "The habit is stored and returned."},
        400: {"model": ErrorEnvelope, "description": "The payload failed schema validation."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such habit or calendar exists."},
        422: {"model": ErrorEnvelope, "description": "A habit rule rejected the edit."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def patch_habit(
    habit_id: UUID,
    payload: HabitPatch,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> HabitOut:
    """Apply a partial edit to one habit."""
    if not payload.model_fields_set:
        raise DomainError("EMPTY_PATCH", "Send at least one field to edit.", 400)
    try:
        habit = habits_service.update(actor, session, habit_id, payload)
    except habits_service.HabitValidationError as exc:
        raise _validation_error(exc) from exc
    if habit is None:
        raise DomainError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
    return habit


@router.delete(
    "/{habit_id}",
    summary="Delete a habit",
    description=(
        "Archives the habit (HAB-11): `state='archived'`, `archived_at` stamped, future "
        "`scheduled` occurrences removed and their blocks released by the next plan. Past "
        "occurrences and the streak history stay and nothing is marked missed. Because the action "
        "is permanent, it needs `?confirm=true`; without it the API answers 409 `CONFIRM_REQUIRED` "
        "with the consequence text in `details.consequence` (UX-3)."
    ),
    response_model=HabitOut,
    responses={
        200: {"description": "Archived; history is intact."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such habit exists."},
        409: {"model": ErrorEnvelope, "description": "Confirmation is required to delete."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def delete_habit(
    habit_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    confirm: Annotated[
        bool, Query(description="Required; the UI confirms the consequence.")
    ] = False,
) -> HabitOut:
    """Archive one habit after an explicit confirmation."""
    try:
        result = habits_service.archive(actor, session, habit_id, confirm=confirm)
    except habits_service.HabitValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
    habit, _consequence = result
    return habit


@router.post(
    "/{habit_id}/log",
    response_model=HabitLogOut,
    summary="Log a habit",
    description=(
        "The one-tap tick: send `done: true`, or `minutes` to add time toward the floor. The "
        "occurrence turns `done` when `actual_min` reaches `min_min` or `done` is true, which "
        "resets the skip counter and extends the streak (HAB-7). `date` defaults to today and may "
        "not be in the future; a partial log below the floor keeps the occurrence `scheduled` and "
        "counts nothing. Logging an ended habit is 409 `HABIT_ENDED` — reactivate it first. "
        "Returns the habit, the occurrence and a 15-second undo token that restores both."
    ),
    responses={
        200: {"description": "The habit, the occurrence and the token that reverts the log."},
        400: {"model": ErrorEnvelope, "description": "Send minutes, done, or both."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such habit exists."},
        409: {"model": ErrorEnvelope, "description": "The habit has ended."},
        422: {"model": ErrorEnvelope, "description": "The date is not loggable."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def log_habit(
    habit_id: UUID,
    payload: HabitLogIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> HabitLogOut:
    """Record one tick or minutes against a habit occurrence."""
    try:
        result = habits_service.log(actor, session, habit_id, payload)
    except habits_service.HabitValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
    habit, occurrence, token = result
    return HabitLogOut(habit=habit, occurrence=occurrence, undo=token)


@router.get(
    "/{habit_id}/skip-preview",
    response_model=HabitSkipPreviewOut,
    summary="Preview a skip",
    description=(
        "HAB-8a: state the consequence before the user confirms. `until` defaults to today, so "
        "omitting it previews skipping just today's occurrence. The response counts the "
        "occurrences in the span, says whether the pause will end the streak and on which day, and "
        "reports the blocks it frees plus the exact `message` the picker shows "
        '("3 occurrences fall in this span — this will end your 14-day streak on Thu 26.").'
    ),
    responses={
        200: {"description": "The span's counts, streak outcome, freed blocks and message."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such habit exists."},
        422: {"model": ErrorEnvelope, "description": "until is earlier than today."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def preview_skip(
    habit_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    until: Annotated[
        date | None, Query(description="Last day of the pause; defaults to today.")
    ] = None,
) -> HabitSkipPreviewOut:
    """Report what a pause would cost and free, without changing anything."""
    del actor
    try:
        preview = habits_service.skip_preview(session, habit_id, until)
    except habits_service.HabitValidationError as exc:
        raise _validation_error(exc) from exc
    if preview is None:
        raise DomainError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
    return preview


@router.post(
    "/{habit_id}/skip",
    response_model=HabitSkipOut,
    summary="Skip a habit",
    description=(
        'HAB-6\'s second and third actions. `scope: "today"` skips one occurrence; '
        '`scope: "until"` skips every still-undecided due date in `[today, until]` and stamps '
        "them with one `skip_batch_id`. Each skip counts toward HAB-7's break, applied in date "
        "order, and the moment the third consecutive skip lands the habit is marked `ended` and "
        "the remaining dates are left untouched (A7, HAB-8). Returns the dates actually skipped, "
        "the blocks freed, the consequence text and a 15-second undo token that restores the "
        "occurrence states and the streak fields."
    ),
    responses={
        200: {"description": "The habit, the skipped dates, freed blocks and the undo token."},
        400: {"model": ErrorEnvelope, "description": "The payload failed schema validation."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such habit exists."},
        409: {"model": ErrorEnvelope, "description": "The habit ended or nothing is left to skip."},
        422: {"model": ErrorEnvelope, "description": "A habit rule rejected the span."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def skip_habit(
    habit_id: UUID,
    payload: HabitSkipIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> HabitSkipOut:
    """Skip the occurrence, or every occurrence up to `until`."""
    try:
        result = habits_service.skip(actor, session, habit_id, payload)
    except habits_service.HabitValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
    habit, skipped, released, consequence, token = result
    return HabitSkipOut(
        habit=habit,
        skipped=skipped,
        released=released,
        consequence=consequence,
        undo=token,
    )


@router.post(
    "/{habit_id}/reactivate",
    response_model=HabitOut,
    summary="Reactivate an ended habit",
    description=(
        "HAB-10: an ended habit resumes with the streak restarted at 0 and the skip counter "
        "cleared; `active_from` becomes today or tomorrow, and the previous `ended_at` is kept in "
        "the activity log. Every past occurrence, the best streak and the compression count stay, "
        "so Insights still shows the old history as a gap rather than a blank line. Reactivating a "
        "habit that has not ended is 409 `NOT_ENDED`."
    ),
    responses={
        200: {"description": "The habit is active again with a fresh streak."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such habit exists."},
        409: {"model": ErrorEnvelope, "description": "The habit has not ended."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def reactivate_habit(
    habit_id: UUID,
    payload: HabitReactivateIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> HabitOut:
    """Restart an ended habit from today or tomorrow."""
    try:
        habit = habits_service.reactivate(actor, session, habit_id, payload)
    except habits_service.HabitValidationError as exc:
        raise _validation_error(exc) from exc
    if habit is None:
        raise DomainError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
    return habit
