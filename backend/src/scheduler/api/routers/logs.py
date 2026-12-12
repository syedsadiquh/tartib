"""Engine log and entity activity endpoints (BE-18)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.logs import ActivityListOut, EngineLogListOut
from scheduler.services import logs as logs_service
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=API_PREFIX, tags=["history"])


@router.get(
    "/log",
    response_model=EngineLogListOut,
    summary="List engine decisions",
    responses={400: {"model": ErrorEnvelope, "description": "A time filter or cursor is invalid."}},
)
def get_engine_log(
    actor_context: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    category: str | None = None,
    rule: str | None = None,
    actor: Literal["user", "agent", "engine", "any"] = "any",
    subject_type: str | None = None,
    subject_id: UUID | None = None,
    from_ts: Annotated[datetime | None, Query(alias="from")] = None,
    to_ts: Annotated[datetime | None, Query(alias="to")] = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> EngineLogListOut:
    del actor_context
    try:
        return logs_service.list_engine_log(
            session,
            category=category,
            rule=rule,
            actor=actor,
            subject_type=subject_type,
            subject_id=subject_id,
            from_ts=from_ts,
            to_ts=to_ts,
            cursor=cursor,
            limit=limit,
        )
    except logs_service.LogReadError as exc:
        raise DomainError(exc.code, exc.message, exc.status) from exc


@router.get(
    "/activity",
    response_model=ActivityListOut,
    summary="List entity activity history",
)
def get_activity(
    actor_context: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    entity_type: str | None = None,
    entity_id: UUID | None = None,
) -> ActivityListOut:
    del actor_context
    return logs_service.list_activity(session, entity_type=entity_type, entity_id=entity_id)
