"""Live version endpoint polled by the open web app (BE-27, D-29)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.version import VersionOut
from scheduler.services import version as version_service
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=API_PREFIX, tags=["meta"])


@router.get(
    "/version",
    response_model=VersionOut,
    summary="Read the live data version",
    description=(
        "Cheap polling endpoint for the open app: returns the database's schedule "
        "version, the latest plan run, the ask count of the proposed plan, how many safe "
        "changes were applied in the last minute, and whether the worker has a fresh "
        "heartbeat. The client refetches its read models when `data_version` changes."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "An unexpected server error occurred."},
    },
)
def read_version(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> VersionOut:
    del actor
    return version_service.read(session)
