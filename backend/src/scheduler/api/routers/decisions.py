"""Decision center, overload levers and day overrides (BE-16)."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.decisions import (
    DayOverrideDeleteOut,
    DayOverrideListOut,
    DayOverrideMutationOut,
    DayOverridePutIn,
    DecisionsOut,
    LeverIn,
    LeverOut,
    TaskLeversOut,
)
from scheduler.services import day_overrides, decisions, habits, tasks
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=API_PREFIX, tags=["decisions"])


def _error(exc: ValueError) -> DomainError:
    return DomainError(exc.code, exc.message, exc.status)  # type: ignore[attr-defined]


@router.get("/decisions", response_model=DecisionsOut, summary="List current decisions")
def list_decisions(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> DecisionsOut:
    del actor
    return decisions.list_decisions(session)


@router.get(
    "/decisions/{task_id}/levers",
    response_model=TaskLeversOut,
    summary="Preview overload levers",
    responses={404: {"model": ErrorEnvelope, "description": "Task not found."}},
)
def get_task_levers(
    task_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskLeversOut:
    del actor
    try:
        return decisions.task_levers(session, task_id)
    except decisions.DecisionError as exc:
        raise _error(exc) from exc


@router.post(
    "/decisions/{task_id}/lever",
    response_model=LeverOut,
    summary="Apply an overload lever",
    responses={
        404: {"model": ErrorEnvelope, "description": "Task, habit or subtask not found."},
        409: {"model": ErrorEnvelope, "description": "The lever is no longer available."},
    },
)
def apply_task_lever(
    task_id: UUID,
    payload: LeverIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> LeverOut:
    try:
        return LeverOut(
            **decisions.apply_lever(actor, session, task_id, payload.lever, payload.params)
        )
    except decisions.DecisionError as exc:
        raise _error(exc) from exc
    except day_overrides.DayOverrideError as exc:
        raise _error(exc) from exc
    except tasks.TaskValidationError as exc:
        raise DomainError(exc.code, exc.message, exc.status, exc.details) from exc
    except habits.HabitValidationError as exc:
        raise DomainError(exc.code, exc.message, exc.status, exc.details) from exc


@router.get(
    "/day-overrides",
    response_model=DayOverrideListOut,
    summary="List day window overrides",
    responses={400: {"model": ErrorEnvelope, "description": "The date range is invalid."}},
)
def list_day_overrides(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
) -> DayOverrideListOut:
    del actor
    try:
        return day_overrides.list_range(session, start, end)
    except day_overrides.DayOverrideError as exc:
        raise _error(exc) from exc


@router.put(
    "/day-overrides/{day}",
    response_model=DayOverrideMutationOut,
    summary="Set a day window override",
    responses={400: {"model": ErrorEnvelope, "description": "The time bounds are invalid."}},
)
def put_day_override(
    day: date,
    payload: DayOverridePutIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> DayOverrideMutationOut:
    try:
        override, undo = day_overrides.put(actor, session, day, payload)
        return DayOverrideMutationOut(override=override, undo=undo)
    except day_overrides.DayOverrideError as exc:
        raise _error(exc) from exc


@router.delete(
    "/day-overrides/{day}",
    response_model=DayOverrideDeleteOut,
    summary="Clear a day window override",
    responses={404: {"model": ErrorEnvelope, "description": "No override exists for the day."}},
)
def delete_day_override(
    day: date,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> DayOverrideDeleteOut:
    try:
        return day_overrides.delete(actor, session, day)
    except day_overrides.DayOverrideError as exc:
        raise _error(exc) from exc
