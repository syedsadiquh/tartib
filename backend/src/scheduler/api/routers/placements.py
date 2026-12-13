"""Direct placement read and action endpoints (BE-15)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.agent import HeldOut
from scheduler.schemas.habits import HabitLogOut
from scheduler.schemas.placements import (
    PlacementActionOut,
    PlacementCreateIn,
    PlacementDetailOut,
    PlacementMoveIn,
    PlacementProgressIn,
)
from scheduler.schemas.tasks import TaskActionOut
from scheduler.services import agents, placements
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/placements", tags=["placements"])


def _domain(error: placements.PlacementError) -> DomainError:
    return DomainError(error.code, error.message, error.status)


@router.get(
    "/{placement_id}",
    response_model=PlacementDetailOut,
    responses={404: {"model": ErrorEnvelope, "description": "Placement not found."}},
)
def get_placement(
    placement_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlacementDetailOut:
    del actor
    result = placements.detail(session, placement_id)
    if result is None:
        raise DomainError("PLACEMENT_NOT_FOUND", "The placement does not exist.", 404)
    return result


@router.post("", response_model=PlacementActionOut, status_code=201)
def create_placement(
    payload: PlacementCreateIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlacementActionOut:
    try:
        return placements.create(actor, session, payload)
    except placements.PlacementError as exc:
        raise _domain(exc) from exc


@router.post("/{placement_id}/move", response_model=PlacementActionOut)
def move_placement(
    placement_id: UUID,
    payload: PlacementMoveIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlacementActionOut | JSONResponse:
    decision = agents.gate(
        actor,
        session,
        scope="blocks.move",
        kind="block_move",
        payload={
            "placement_id": str(placement_id),
            "move": payload.model_dump(mode="json", exclude_unset=True),
        },
        summary=f"Move block {placement_id}",
    )
    if isinstance(decision, agents.Held):
        return JSONResponse(
            status_code=202,
            content=HeldOut(proposal_id=decision.proposal_id).model_dump(mode="json"),
        )
    actor = decision
    try:
        result = placements.move(actor, session, placement_id, payload.start, payload.end)
    except placements.PlacementError as exc:
        raise _domain(exc) from exc
    if result is None:
        raise DomainError("PLACEMENT_NOT_FOUND", "The placement does not exist.", 404)
    return result


@router.post("/{placement_id}/unpin", response_model=PlacementActionOut)
def unpin_placement(
    placement_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> PlacementActionOut:
    try:
        result = placements.unpin(actor, session, placement_id)
    except placements.PlacementError as exc:
        raise _domain(exc) from exc
    if result is None:
        raise DomainError("PLACEMENT_NOT_FOUND", "The placement does not exist.", 404)
    return result


@router.post(
    "/{placement_id}/progress",
    response_model=TaskActionOut | HabitLogOut,
)
def progress_placement(
    placement_id: UUID,
    payload: PlacementProgressIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskActionOut | HabitLogOut:
    try:
        result = placements.progress(actor, session, placement_id, payload.minutes)
    except placements.PlacementError as exc:
        raise _domain(exc) from exc
    if result is None:
        raise DomainError("PLACEMENT_NOT_FOUND", "The placement does not exist.", 404)
    return result
