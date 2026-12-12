"""Day-edge overrides for the Make time lever (BE-16, D-21)."""

from __future__ import annotations

from datetime import date, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID, DayOverride
from scheduler.schemas.decisions import (
    DayOverrideDeleteOut,
    DayOverrideListOut,
    DayOverrideOut,
    DayOverridePutIn,
)
from scheduler.schemas.undo import UndoOut
from scheduler.services import activity, jobs, undo
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings


class DayOverrideError(ValueError):
    """An expected day-override request failure."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _out(row: DayOverride) -> DayOverrideOut:
    return DayOverrideOut(
        date=row.date,
        earliest_block=row.earliest_block,
        latest_block_end=row.latest_block_end,
        reason=row.reason,
        created_by=row.created_by,
    )


def list_range(session: Session, start: date, end: date) -> DayOverrideListOut:
    if end < start:
        raise DayOverrideError(
            "INVALID_DATE_RANGE", "The end date must not precede the start date.", 400
        )
    rows = session.scalars(
        select(DayOverride)
        .where(
            DayOverride.user_id == OWNER_ID,
            DayOverride.date >= start,
            DayOverride.date <= end,
        )
        .order_by(DayOverride.date)
    ).all()
    return DayOverrideListOut(items=[_out(row) for row in rows])


def _snapshot(row: DayOverride | None) -> dict[str, Any]:
    if row is None:
        return {"exists": False}
    return {
        "exists": True,
        "date": row.date.isoformat(),
        "earliest_block": row.earliest_block.isoformat() if row.earliest_block else None,
        "latest_block_end": row.latest_block_end.isoformat() if row.latest_block_end else None,
        "reason": row.reason,
        "created_by": row.created_by,
    }


def _queue(session: Session) -> None:
    settings = get_settings(session)
    jobs.enqueue_replan(session, "settings", settings.block_rules.replan_debounce_sec)


def _restore(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    day = date.fromisoformat(str(args["date"]))
    row = session.get(DayOverride, (OWNER_ID, day))
    if not args.get("exists"):
        if row is not None:
            session.delete(row)
        activity.record(
            actor, session, "day_override", None, "restored", f"Restored {day} window", {}
        )
        _queue(session)
        return
    if row is None:
        row = DayOverride(user_id=OWNER_ID, date=day, created_by=actor.actor)
        session.add(row)
    row.earliest_block = (
        time.fromisoformat(str(args["earliest_block"])) if args.get("earliest_block") else None
    )
    row.latest_block_end = (
        time.fromisoformat(str(args["latest_block_end"])) if args.get("latest_block_end") else None
    )
    row.reason = str(args.get("reason", ""))
    row.created_by = actor.actor
    activity.record(actor, session, "day_override", None, "restored", f"Restored {day} window", {})
    _queue(session)


undo.register_handler("day_overrides.restore", _restore)


def put(
    actor: ActorContext,
    session: Session,
    day: date,
    payload: DayOverridePutIn,
) -> tuple[DayOverrideOut, UndoOut]:
    fields = payload.model_fields_set
    if not fields.intersection({"earliest_block", "latest_block_end"}):
        raise DayOverrideError("EMPTY_OVERRIDE", "Set at least one day edge.")
    row = session.get(DayOverride, (OWNER_ID, day))
    old = _snapshot(row)
    if row is None:
        row = DayOverride(user_id=OWNER_ID, date=day, created_by=actor.actor)
        session.add(row)
    if "earliest_block" in fields:
        row.earliest_block = payload.earliest_block
    if "latest_block_end" in fields:
        row.latest_block_end = payload.latest_block_end
    row.reason = payload.reason
    row.created_by = actor.actor
    session.flush()
    activity.record(
        actor,
        session,
        "day_override",
        None,
        "updated",
        f"Changed {day} window",
        {
            "earliest_block": row.earliest_block.isoformat() if row.earliest_block else None,
            "latest_block_end": row.latest_block_end.isoformat() if row.latest_block_end else None,
            "reason": row.reason,
        },
    )
    _queue(session)
    token = undo.register(
        actor,
        session,
        "day_override",
        {"service": "day_overrides.restore", "args": {"date": day.isoformat(), **old}},
        f"Undo day window for {day}",
    )
    return _out(row), token


def delete(actor: ActorContext, session: Session, day: date) -> DayOverrideDeleteOut:
    row = session.get(DayOverride, (OWNER_ID, day))
    if row is None:
        raise DayOverrideError("DAY_OVERRIDE_NOT_FOUND", f"No day override exists for {day}.", 404)
    old = _snapshot(row)
    session.delete(row)
    session.flush()
    activity.record(actor, session, "day_override", None, "deleted", f"Cleared {day} window", {})
    _queue(session)
    token = undo.register(
        actor,
        session,
        "day_override",
        {"service": "day_overrides.restore", "args": {"date": day.isoformat(), **old}},
        f"Undo day window for {day}",
    )
    return DayOverrideDeleteOut(deleted=True, undo=token)
