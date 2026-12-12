"""Habit creation, editing, listing and archival (BE-10).

Habits carry a window, an ideal duration and a floor. The floor is absolute (HAB-4), so a habit
whose ``min_min`` equals ``ideal_min`` is *hard*: it can never be compressed, and asking for
compression is silently corrected rather than rejected (HAB-2).
"""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.models import (
    OWNER_ID,
    Calendar,
    Habit,
    HabitOccurrence,
    Placement,
)
from scheduler.schemas.common import PlacementBrief
from scheduler.schemas.habits import HabitIn, HabitListOut, HabitOut, HabitPatch, HabitTodayOut
from scheduler.seed.defaults import HABIT_SKIP_BREAK_THRESHOLD
from scheduler.services import activity, jobs
from scheduler.services.actor import ActorContext, stamp
from scheduler.services.settings import AppSettings, get_settings

AGENT_PREFIX = "agent:"


class HabitValidationError(ValueError):
    """A request reached the habit service but violates a habit rule."""

    def __init__(
        self,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        status: int = 422,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}
        self.status = status


def _today(settings: AppSettings) -> date:
    return now().astimezone(ZoneInfo(settings.general.timezone)).date()


def _check_priority(settings: AppSettings, key: str | None) -> None:
    if key is None:
        return
    enabled = {
        entry.key for entry in settings.vocabulary if entry.kind == "priority" and entry.enabled
    }
    if key not in enabled:
        raise HabitValidationError(
            "UNKNOWN_VOCAB",
            f"priority_key '{key}' is not an enabled priority option.",
            {"field": "priority_key", "kind": "priority", "key": key},
        )


def _check_window(start: time, end: time) -> None:
    if start >= end:
        raise HabitValidationError(
            "INVALID_WINDOW",
            "not_before must be earlier than not_after.",
            {"not_before": start.isoformat(), "not_after": end.isoformat()},
        )


def _check_durations(ideal: int, floor: int) -> None:
    if floor > ideal:
        raise HabitValidationError(
            "MIN_ABOVE_IDEAL",
            "min_min cannot exceed ideal_min.",
            {"ideal_min": ideal, "min_min": floor},
        )


def _check_calendar(session: Session, calendar_id: UUID | None) -> None:
    if calendar_id is None:
        return
    exists = session.scalar(
        select(Calendar.id).where(Calendar.id == calendar_id, Calendar.user_id == OWNER_ID)
    )
    if exists is None:
        raise HabitValidationError(
            "CALENDAR_NOT_FOUND",
            f"Calendar {calendar_id} does not exist.",
            {"calendar_id": str(calendar_id)},
            status=404,
        )


def _is_hard(habit: Habit) -> bool:
    """HAB-2: a habit at its floor cannot be compressed."""
    return habit.min_min == habit.ideal_min


def _block(session: Session, habit: Habit, day: date) -> PlacementBrief | None:
    """The habit's active block for the day the workspace is looking at, if any."""
    row = session.execute(
        select(Placement, Calendar.color)
        .join(Calendar, Calendar.id == Placement.calendar_id)
        .where(
            Placement.ref_type == "habit",
            Placement.ref_id == habit.id,
            Placement.status == "active",
            Placement.local_date == day,
        )
        .order_by(Placement.start_at)
        .limit(1)
    ).first()
    if row is None:
        return None
    placement, color = row
    meta = placement.meta or {}
    return PlacementBrief(
        id=placement.id,
        kind=placement.kind,
        start=placement.start_at,
        end=placement.end_at,
        minutes=int((placement.end_at - placement.start_at).total_seconds() // 60),
        calendar_id=placement.calendar_id,
        calendar_color=color,
        pinned=placement.pinned,
        chunk_index=meta.get("chunk_index"),
        chunk_count=meta.get("chunk_count"),
    )


def habit_out(session: Session, habit: Habit, settings: AppSettings) -> HabitOut:
    """Assemble the API view of one habit, including today's occurrence."""
    today = _today(settings)
    occurrence = session.scalar(
        select(HabitOccurrence).where(
            HabitOccurrence.habit_id == habit.id, HabitOccurrence.date == today
        )
    )
    week_start = today - timedelta(days=today.weekday())
    compressed = session.scalar(
        select(func.count(HabitOccurrence.id)).where(
            HabitOccurrence.habit_id == habit.id,
            HabitOccurrence.date >= week_start,
            HabitOccurrence.compressed_min > 0,
        )
    )
    return HabitOut(
        id=habit.id,
        name=habit.name,
        weekdays=list(habit.weekdays),
        ideal_min=habit.ideal_min,
        min_min=habit.min_min,
        not_before=habit.not_before,
        not_after=habit.not_after,
        ideal_time=habit.ideal_time,
        priority_key=habit.priority_key,
        compressible=habit.compressible,
        calendar_id=habit.calendar_id,
        state=habit.state,
        streak_current=habit.streak_current,
        streak_best=habit.streak_best,
        consecutive_skips=habit.consecutive_skips,
        skip_warning=habit.consecutive_skips == HABIT_SKIP_BREAK_THRESHOLD - 1,
        compressions_this_week=int(compressed or 0),
        is_hard=_is_hard(habit),
        today=HabitTodayOut(
            date=today,
            occurrence_state=occurrence.state if occurrence is not None else None,  # type: ignore[arg-type]
            planned_min=occurrence.planned_min if occurrence is not None else None,
            actual_min=occurrence.actual_min if occurrence is not None else 0,
            compressed_min=occurrence.compressed_min if occurrence is not None else 0,
            block=_block(session, habit, today),
        ),
        active_from=habit.active_from,
        ended_at=habit.ended_at,
        archived_at=habit.archived_at,
        created_by=habit.created_by,
        created_auto_approved=habit.created_auto_approved,
        updated_by=habit.updated_by,
        updated_auto_approved=habit.updated_auto_approved,
        is_ai=habit.created_by.startswith(AGENT_PREFIX)
        or habit.updated_by.startswith(AGENT_PREFIX),
        is_auto=habit.created_auto_approved or habit.updated_auto_approved,
        created_at=habit.created_at,
        updated_at=habit.updated_at,
    )


def _load(session: Session, habit_id: UUID) -> Habit | None:
    return session.scalar(select(Habit).where(Habit.id == habit_id, Habit.user_id == OWNER_ID))


def create(actor: ActorContext, session: Session, payload: HabitIn) -> HabitOut:
    """Validate and insert one habit, filling every unset field from settings (SET-9)."""
    settings = get_settings(session)
    defaults = settings.habit_defaults
    floor = payload.min_min if payload.min_min is not None else defaults.min_min
    ideal = payload.ideal_min
    start = payload.not_before or defaults.not_before
    end = payload.not_after or defaults.not_after
    priority = payload.priority_key or defaults.priority_key
    _check_durations(ideal, floor)
    _check_window(start, end)
    _check_priority(settings, priority)
    _check_calendar(session, payload.calendar_id)

    habit = Habit(
        user_id=OWNER_ID,
        name=payload.name,
        weekdays=list(payload.weekdays),
        ideal_min=ideal,
        min_min=floor,
        not_before=start,
        not_after=end,
        ideal_time=payload.ideal_time,
        priority_key=priority,
        # HAB-2: at the floor there is no flex, so the habit is never compressible.
        compressible=False
        if floor == ideal
        else (payload.compressible if payload.compressible is not None else defaults.compressible),
        calendar_id=payload.calendar_id,
        state="active",
        active_from=_today(settings),
    )
    stamp(actor, habit, created=True)
    session.add(habit)
    session.flush()
    activity.record(
        actor,
        session,
        "habit",
        habit.id,
        "created",
        f"Created habit '{habit.name}'",
        {"weekdays": list(habit.weekdays), "ideal_min": habit.ideal_min},
    )
    jobs.enqueue_replan(session, "habit_change", settings.block_rules.replan_debounce_sec)
    session.flush()
    return habit_out(session, habit, settings)


def update(
    actor: ActorContext, session: Session, habit_id: UUID, patch: HabitPatch
) -> HabitOut | None:
    """Apply the sent fields, re-validating the window and the floor (HAB-1, HAB-4)."""
    habit = _load(session, habit_id)
    if habit is None or habit.archived_at is not None:
        return None
    settings = get_settings(session)
    values = patch.model_dump(exclude_unset=True)

    ideal = values.get("ideal_min") or habit.ideal_min
    floor = values.get("min_min") or habit.min_min
    start = values.get("not_before") or habit.not_before
    end = values.get("not_after") or habit.not_after
    _check_durations(ideal, floor)
    _check_window(start, end)
    if "priority_key" in values:
        _check_priority(settings, values["priority_key"])
    if "calendar_id" in values:
        _check_calendar(session, values["calendar_id"])

    if "name" in values and values["name"] is not None:
        habit.name = values["name"]
    if "weekdays" in values and values["weekdays"] is not None:
        habit.weekdays = list(values["weekdays"])
    habit.ideal_min = ideal
    habit.min_min = floor
    habit.not_before = start
    habit.not_after = end
    if "ideal_time" in values:
        habit.ideal_time = values["ideal_time"]
    if "priority_key" in values and values["priority_key"] is not None:
        habit.priority_key = values["priority_key"]
    if "calendar_id" in values:
        habit.calendar_id = values["calendar_id"]
    if "compressible" in values and values["compressible"] is not None:
        habit.compressible = values["compressible"]
    # HAB-2 always wins: at the floor the habit cannot be compressed.
    if _is_hard(habit):
        habit.compressible = False

    stamp(actor, habit)
    activity.record(
        actor,
        session,
        "habit",
        habit.id,
        "updated",
        f"Updated habit '{habit.name}'",
        {"fields": sorted(values)},
    )
    jobs.enqueue_replan(session, "habit_change", settings.block_rules.replan_debounce_sec)
    session.flush()
    return habit_out(session, habit, settings)


def get(session: Session, habit_id: UUID) -> HabitOut | None:
    """Return one habit, archived ones included, or None."""
    habit = _load(session, habit_id)
    if habit is None:
        return None
    return habit_out(session, habit, get_settings(session))


def list_habits(session: Session, include: set[str]) -> HabitListOut:
    """Group habits by state; only the requested buckets are filled (BE-10)."""
    settings = get_settings(session)
    rows = session.scalars(
        select(Habit)
        .where(Habit.user_id == OWNER_ID, Habit.state.in_(include))
        .order_by(Habit.ideal_time.asc().nullslast(), Habit.name.asc(), Habit.id)
    ).all()
    buckets: dict[str, list[HabitOut]] = {"active": [], "ended": [], "archived": []}
    for habit in rows:
        buckets.setdefault(habit.state, []).append(habit_out(session, habit, settings))
    counts = {
        state: int(
            session.scalar(
                select(func.count(Habit.id)).where(Habit.user_id == OWNER_ID, Habit.state == state)
            )
            or 0
        )
        for state in ("active", "ended", "archived")
    }
    return HabitListOut(
        active=buckets["active"],
        ended=buckets["ended"],
        archived=buckets["archived"],
        counts=counts,
    )


def _future_occurrences(session: Session, habit: Habit, today: date) -> list[HabitOccurrence]:
    return list(
        session.scalars(
            select(HabitOccurrence).where(
                HabitOccurrence.habit_id == habit.id,
                HabitOccurrence.date >= today,
                HabitOccurrence.state == "scheduled",
            )
        ).all()
    )


def _consequence(session: Session, habit: Habit, today: date) -> str:
    future = len(_future_occurrences(session, habit, today))
    window = f"{habit.not_before.strftime('%H:%M')}–{habit.not_after.strftime('%H:%M')}"
    return (
        f"Deleting “{habit.name}” ends the habit permanently and removes {future} scheduled "
        f"occurrence(s) and their future blocks ({window}). Past occurrences and the streak "
        f"history stay. Nothing will be marked missed."
    )


def archive(
    actor: ActorContext, session: Session, habit_id: UUID, *, confirm: bool
) -> tuple[HabitOut, str] | None:
    """HAB-11: archive the habit, drop future scheduled occurrences, keep history."""
    habit = _load(session, habit_id)
    if habit is None:
        return None
    settings = get_settings(session)
    today = _today(settings)
    consequence = _consequence(session, habit, today)
    if not confirm:
        raise HabitValidationError(
            "CONFIRM_REQUIRED",
            "Deleting a habit needs explicit confirmation.",
            {"consequence": consequence},
            status=409,
        )
    removed = len(_future_occurrences(session, habit, today))
    session.execute(
        delete(HabitOccurrence).where(
            HabitOccurrence.habit_id == habit.id,
            HabitOccurrence.date >= today,
            HabitOccurrence.state == "scheduled",
        )
    )
    habit.state = "archived"
    habit.archived_at = now()
    stamp(actor, habit)
    activity.record(
        actor,
        session,
        "habit",
        habit.id,
        "archived",
        f"Archived habit '{habit.name}'",
        {"removed_occurrences": removed, "consequence": consequence},
    )
    jobs.enqueue_replan(session, "habit_change", settings.block_rules.replan_debounce_sec)
    session.flush()
    return habit_out(session, habit, settings), consequence
