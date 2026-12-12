"""Today and Week read endpoints (BE-17)."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.constants import API_PREFIX
from scheduler.schemas.today import TodayOut, WeekOut
from scheduler.services import read_models
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=API_PREFIX, tags=["read models"])


@router.get("/today", response_model=TodayOut, summary="Get today's schedule")
def get_today(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    proposals: Annotated[bool, Query()] = False,
) -> TodayOut:
    del actor
    return read_models.today(session, proposals=proposals)


@router.get("/week", response_model=WeekOut, summary="Get a week's schedule")
def get_week(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    from_date: Annotated[date | None, Query(alias="from")] = None,
    proposals: Annotated[bool, Query()] = False,
) -> WeekOut:
    del actor
    return read_models.week(session, from_date, proposals=proposals)
