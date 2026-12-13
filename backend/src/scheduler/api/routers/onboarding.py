"""First-run onboarding endpoints (BE-25, wireframe 05, WEB-27)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.onboarding import (
    HabitSuggestionsOut,
    OnboardingStateOut,
    OnboardingStepIn,
)
from scheduler.services import onboarding
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/onboarding", tags=["onboarding"])

_DOCS = """\
The first-run flow (wireframe 05): which steps are done and, for the last one, habits
proposed from the recurring series already in the owner's calendars. Nothing is created by
reading a suggestion — accepting one is an ordinary `POST /api/v1/habits`."""


@router.get(
    "/state",
    response_model=OnboardingStateOut,
    summary="Read the first-run steps",
    description=f"{_DOCS}\n\nA step that was never touched counts as not done.",
    responses={401: {"model": ErrorEnvelope, "description": "Authentication is required."}},
)
def read_state(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> OnboardingStateOut:
    """Return the four steps and whether the first run is complete."""
    del actor
    return onboarding.state(session)


@router.post(
    "/step",
    response_model=OnboardingStateOut,
    summary="Mark a first-run step done",
    description=f"{_DOCS}\n\nWrites through the audited settings writer, so `updated_by` and the "
    "settings audit trail record who finished the step.",
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        422: {"model": ErrorEnvelope, "description": "The step name is not one of the four."},
    },
)
def mark_step(
    payload: OnboardingStepIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> OnboardingStateOut:
    """Set one step's flag; `done: false` re-opens it."""
    try:
        return onboarding.set_step(actor, session, payload.step, payload.done)
    except onboarding.OnboardingValidationError as error:
        raise DomainError("UNKNOWN_ONBOARDING_STEP", error.message, error.status) from error


@router.get(
    "/habit-suggestions",
    response_model=HabitSuggestionsOut,
    summary="Suggest habits from recurring calendar events",
    description=f"{_DOCS}\n\nReads the next planning window of every calendar the app reads or "
    "writes, groups the instances by `recurringEventId`, and proposes the median duration, the "
    "weekdays it lands on, the earliest start and latest end with 30 minutes of slack, and the "
    "most common start time. Local times use the settings timezone.",
    responses={401: {"model": ErrorEnvelope, "description": "Authentication is required."}},
)
def read_habit_suggestions(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> HabitSuggestionsOut:
    """Propose habits for series the owner already keeps."""
    del actor
    return onboarding.habit_suggestions(session)
