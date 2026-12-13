"""Plan run and proposal endpoints (BE-13)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.agent import HeldOut
from scheduler.schemas.plan import PlanApplyIn, PlanRejectIn, PlanRunIn, PlanRunOut, PlanRunsOut
from scheduler.services import agents, planning
from scheduler.services import apply as apply_service
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/plan", tags=["plan"])


def _domain(error: planning.PlanningError) -> DomainError:
    return DomainError(error.code, error.message, error.status)


def _apply_domain(error: apply_service.ApplyError) -> DomainError:
    return DomainError(error.code, error.message, error.status)


@router.post(
    "/apply",
    response_model=PlanRunOut,
    summary="Apply accepted plan changes",
    description="Writes accepted changes through the calendar writer and stores them atomically.",
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "The plan run does not exist."},
        409: {"model": ErrorEnvelope, "description": "The plan is stale or requirements conflict."},
        422: {
            "model": ErrorEnvelope,
            "description": "The request is invalid or confirmation is missing.",
        },
        502: {
            "model": ErrorEnvelope,
            "description": "Calendar write failed and rollback was attempted.",
        },
    },
)
def apply_plan(
    payload: PlanApplyIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlanRunOut | Response:
    decision = agents.gate(
        actor,
        session,
        scope="plan.apply",
        kind="plan_apply",
        payload={"plan_run_id": str(payload.plan_run_id), "accept": list(payload.accept)},
        summary=f"Apply plan run {payload.plan_run_id}",
    )
    if isinstance(decision, agents.Held):
        return JSONResponse(
            status_code=202,
            content=HeldOut(proposal_id=decision.proposal_id).model_dump(mode="json"),
        )
    actor = decision
    try:
        return apply_service.apply(
            actor,
            session,
            payload.plan_run_id,
            payload.accept,
            overrides={key: value.model_dump() for key, value in payload.overrides.items()},
            confirm=payload.confirm,
        )
    except apply_service.ApplyError as exc:
        raise _apply_domain(exc) from exc


@router.post(
    "/run",
    response_model=PlanRunOut,
    summary="Run the scheduler",
    description="Builds a database snapshot and stores a proposed plan without applying changes.",
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "The plan could not be computed."},
    },
)
def run_plan(
    payload: PlanRunIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlanRunOut:
    return planning.run(actor, session, "manual", drop_hints=payload.drop_hints)


@router.get(
    "/current",
    response_model=PlanRunOut,
    summary="Get the current proposal",
    responses={
        204: {"description": "There is no active proposed plan."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
    },
)
def current_plan(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlanRunOut | Response:
    del actor
    result = planning.get_current(session)
    return result if result is not None else Response(status_code=204)


@router.get(
    "/diff",
    response_model=PlanRunOut,
    summary="Get the current diff or compute one",
    description="Returns the proposed run, creating a new manual dry run when none exists.",
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "The plan could not be computed."},
    },
)
def plan_diff(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlanRunOut:
    result = planning.get_current(session)
    return result if result is not None else planning.run(actor, session, "manual")


@router.post(
    "/reject",
    response_model=PlanRunOut,
    summary="Reject proposed changes",
    description="Suppresses selected deterministic changes for 24 hours.",
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "The run or a change does not exist."},
        409: {"model": ErrorEnvelope, "description": "The plan is no longer proposed."},
    },
)
def reject_plan(
    payload: PlanRejectIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlanRunOut:
    try:
        return planning.reject(actor, session, payload.plan_run_id, payload.change_ids)
    except planning.PlanningError as exc:
        raise _domain(exc) from exc


@router.get(
    "/runs",
    response_model=PlanRunsOut,
    summary="List recent plan runs",
    responses={401: {"model": ErrorEnvelope, "description": "Authentication is required."}},
)
def list_plan_runs(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PlanRunsOut:
    del actor
    return PlanRunsOut(runs=planning.list_runs(session, limit))
