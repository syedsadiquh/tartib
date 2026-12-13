"""Habit creation, editing, listing and archival (BE-10).

Habits carry a window, an ideal duration and a floor. The floor is absolute (HAB-4), so a habit
whose ``min_min`` equals ``ideal_min`` is *hard*: it can never be compressed, and asking for
compression is silently corrected rather than rejected (HAB-2).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine import OccurrenceIn, PlanInput, plan, what_if
from scheduler.models import (
    OWNER_ID,
    Calendar,
    EngineLog,
    Habit,
    HabitOccurrence,
    Placement,
)
from scheduler.schemas.common import PlacementBrief
from scheduler.schemas.habits import (
    FreedIntervalOut,
    HabitIn,
    HabitListOut,
    HabitLogIn,
    HabitOccurrenceOut,
    HabitOut,
    HabitPatch,
    HabitReactivateIn,
    HabitSkipIn,
    HabitSkipPreviewOut,
    HabitTodayOut,
)
from scheduler.schemas.undo import UndoOut
from scheduler.seed.defaults import HABIT_SKIP_BREAK_THRESHOLD
from scheduler.services import activity, jobs, streaks, undo
from scheduler.services import snapshot as snapshot_service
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


# --- occurrence helpers (BE-11) -------------------------------------------------


#: Rule code stamped on the nightly miss (WK-03); the Log screen groups by it.
ROLLOVER_RULE = "HAB_MISSED"


def _due_on(habit: Habit, day: date) -> bool:
    """Whether the habit expects an occurrence on this date."""
    return day.isoweekday() in habit.weekdays and day >= habit.active_from


def _due_dates(habit: Habit, start: date, end: date) -> list[date]:
    """Every due date in the inclusive span, in order."""
    days = (start + timedelta(days=offset) for offset in range((end - start).days + 1))
    return [day for day in days if _due_on(habit, day)]


def _occurrence_for(session: Session, habit: Habit, day: date) -> HabitOccurrence:
    """Return the occurrence row for `day`, creating it lazily when the habit is due."""
    row = session.scalar(
        select(HabitOccurrence).where(
            HabitOccurrence.habit_id == habit.id, HabitOccurrence.date == day
        )
    )
    if row is not None:
        return row
    if not _due_on(habit, day):
        raise HabitValidationError(
            "NOT_DUE",
            f"'{habit.name}' is not due on {day.isoformat()}.",
            {"date": day.isoformat(), "weekdays": list(habit.weekdays)},
        )
    row = HabitOccurrence(
        habit_id=habit.id, date=day, state="scheduled", planned_min=habit.ideal_min
    )
    session.add(row)
    session.flush()
    return row


def rollover_misses(actor: ActorContext, session: Session, day: date) -> list[UUID]:
    """Mark every active habit due on ``day`` that was never decided as missed (HAB-9, D-17).

    Idempotent: a second pass finds ``missed`` rows and changes nothing. Habits that are not
    due that weekday, and habits whose state is ``ended`` or ``archived``, are left alone
    (HAB-11) — a habit the owner ended must not be punished at midnight.
    """
    habits = session.scalars(
        select(Habit).where(Habit.user_id == OWNER_ID, Habit.state == "active")
    ).all()
    decided_at = now()
    missed: list[UUID] = []
    for habit in habits:
        if not _due_on(habit, day):
            continue
        occurrence = _occurrence_for(session, habit, day)
        if occurrence.state != "scheduled":
            continue
        streaks.on_missed(habit, occurrence, decided_at)
        occurrence.decided_by = actor.actor
        occurrence.decided_auto_approved = actor.auto_approved
        stamp(actor, habit)
        title = f"{habit.name} missed — streak reset"
        activity.record(
            actor,
            session,
            "habit",
            habit.id,
            "missed",
            title,
            {"date": day.isoformat(), "streak_best": habit.streak_best},
        )
        session.add(
            EngineLog(
                user_id=OWNER_ID,
                rule=ROLLOVER_RULE,
                category="system",
                subject_type="habit",
                subject_id=habit.id,
                title=title,
                detail=f"The {day.isoformat()} occurrence passed undecided.",
                effect={"date": day.isoformat(), "streak_current": habit.streak_current},
                actor=actor.actor,
                auto_approved=actor.auto_approved,
            )
        )
        missed.append(habit.id)
    session.flush()
    return missed


def occurrence_out(occurrence: HabitOccurrence) -> HabitOccurrenceOut:
    """Mirror one occurrence row for the API."""
    return HabitOccurrenceOut(
        date=occurrence.date,
        state=occurrence.state,  # type: ignore[arg-type]
        planned_min=occurrence.planned_min,
        actual_min=occurrence.actual_min,
        compressed_min=occurrence.compressed_min,
        skip_batch_id=occurrence.skip_batch_id,
        decided_at=occurrence.decided_at,
        decided_by=occurrence.decided_by,
    )


def _require_active(habit: Habit) -> None:
    if habit.state == "ended":
        raise HabitValidationError(
            "HABIT_ENDED",
            f"'{habit.name}' has ended; reactivate it first (HAB-10).",
            {"habit_id": str(habit.id), "state": habit.state},
            status=409,
        )


def _freed(session: Session, habit: Habit, days: list[date]) -> list[FreedIntervalOut]:
    """Blocks the pause releases, in start order, in the settings timezone (HAB-6, HAB-12).

    Postgres hands ``timestamptz`` back in the session zone, which is UTC, so a block the
    owner sees as 18:30–19:15 would be reported as 13:00–13:45 and its day label could land
    on the wrong date. The conversion happens here, once, so every reader of the DTO — the
    message and the UI — gets the owner's clock.
    """
    if not days:
        return []
    rows = session.scalars(
        select(Placement)
        .join(HabitOccurrence, Placement.ref_id == HabitOccurrence.id)
        .where(
            Placement.ref_type == "habit",
            HabitOccurrence.habit_id == habit.id,
            HabitOccurrence.date.in_(days),
            Placement.status == "active",
            Placement.local_date.in_(days),
        )
        .order_by(Placement.start_at)
    ).all()
    zone = ZoneInfo(get_settings(session).general.timezone)
    return [
        FreedIntervalOut(start=row.start_at.astimezone(zone), end=row.end_at.astimezone(zone))
        for row in rows
    ]


def _habit_snapshot(habit: Habit) -> dict[str, Any]:
    """The streak fields an inverse action restores."""
    return {
        "streak_current": habit.streak_current,
        "streak_best": habit.streak_best,
        "consecutive_skips": habit.consecutive_skips,
        "state": habit.state,
        "ended_at": habit.ended_at.isoformat() if habit.ended_at else None,
        "updated_by": habit.updated_by,
        "updated_auto_approved": habit.updated_auto_approved,
    }


def _restore_habit(actor: ActorContext, habit: Habit, snapshot: dict[str, Any]) -> None:
    habit.streak_current = int(snapshot["streak_current"])
    habit.streak_best = int(snapshot["streak_best"])
    habit.consecutive_skips = int(snapshot["consecutive_skips"])
    habit.state = str(snapshot["state"])
    ended = snapshot.get("ended_at")
    habit.ended_at = datetime.fromisoformat(str(ended)) if ended else None
    habit.updated_by = str(snapshot.get("updated_by") or actor.actor)
    habit.updated_auto_approved = bool(snapshot.get("updated_auto_approved", False))


def _occurrence_snapshot(occurrence: HabitOccurrence | None, day: date) -> dict[str, Any]:
    if occurrence is None:
        return {"date": day.isoformat(), "existed": False}
    return {
        "date": day.isoformat(),
        "existed": True,
        "state": occurrence.state,
        "planned_min": occurrence.planned_min,
        "actual_min": occurrence.actual_min,
        "compressed_min": occurrence.compressed_min,
        "skip_batch_id": str(occurrence.skip_batch_id) if occurrence.skip_batch_id else None,
        "decided_at": occurrence.decided_at.isoformat() if occurrence.decided_at else None,
        "decided_by": occurrence.decided_by,
        "decided_auto_approved": occurrence.decided_auto_approved,
    }


def _restore_occurrence(session: Session, habit: Habit, snapshot: dict[str, Any]) -> None:
    """Reinstate one occurrence row, deleting it when the action created it."""
    day = date.fromisoformat(str(snapshot["date"]))
    row = session.scalar(
        select(HabitOccurrence).where(
            HabitOccurrence.habit_id == habit.id, HabitOccurrence.date == day
        )
    )
    if not snapshot.get("existed"):
        if row is not None:
            session.delete(row)
        return
    if row is None:
        row = HabitOccurrence(habit_id=habit.id, date=day)
        session.add(row)
    row.state = str(snapshot["state"])
    row.planned_min = snapshot.get("planned_min")
    row.actual_min = int(snapshot.get("actual_min", 0))
    row.compressed_min = int(snapshot.get("compressed_min", 0))
    batch = snapshot.get("skip_batch_id")
    row.skip_batch_id = UUID(str(batch)) if batch else None
    decided = snapshot.get("decided_at")
    row.decided_at = datetime.fromisoformat(str(decided)) if decided else None
    row.decided_by = snapshot.get("decided_by")
    row.decided_auto_approved = bool(snapshot.get("decided_auto_approved", False))


def _load_active(session: Session, habit_id: UUID) -> Habit | None:
    habit = _load(session, habit_id)
    if habit is None or habit.archived_at is not None:
        return None
    _require_active(habit)
    return habit


# --- log (HAB-5, HAB-6) ---------------------------------------------------------


def log(
    actor: ActorContext, session: Session, habit_id: UUID, payload: HabitLogIn
) -> tuple[HabitOut, HabitOccurrenceOut, UndoOut] | None:
    """Tick or add minutes; the occurrence turns `done` at the floor (HAB-4)."""
    habit = _load_active(session, habit_id)
    if habit is None:
        return None
    settings = get_settings(session)
    today = _today(settings)
    if payload.minutes is None and payload.done is None:
        raise HabitValidationError(
            "EMPTY_LOG", "Send `minutes`, `done: true`, or both.", {"habit_id": str(habit.id)}, 400
        )
    day = payload.date or today
    if day > today:
        raise HabitValidationError(
            "FUTURE_DATE",
            "A habit cannot be logged before its date arrives.",
            {"date": day.isoformat(), "today": today.isoformat()},
        )
    if day < habit.active_from:
        raise HabitValidationError(
            "BEFORE_ACTIVE",
            "This date predates the habit's active period.",
            {"date": day.isoformat(), "active_from": habit.active_from.isoformat()},
        )
    existing = session.scalar(
        select(HabitOccurrence).where(
            HabitOccurrence.habit_id == habit.id, HabitOccurrence.date == day
        )
    )
    occurrence_snapshot = _occurrence_snapshot(existing, day)
    habit_snapshot = _habit_snapshot(habit)
    occurrence = _occurrence_for(session, habit, day)

    if payload.minutes is not None:
        occurrence.actual_min = min(occurrence.actual_min + payload.minutes, habit.ideal_min)
    if occurrence.planned_min is None:
        occurrence.planned_min = habit.ideal_min
    if payload.done is True and occurrence.actual_min < habit.ideal_min:
        # A tick means the planned duration happened; the calendar event is truncated to match.
        occurrence.actual_min = habit.ideal_min
    already_done = occurrence.state == "done"
    decided_at = now()
    done = payload.done is True or occurrence.actual_min >= habit.min_min
    if done and not already_done:
        streaks.on_done(habit, occurrence, decided_at)
        occurrence.decided_by = actor.actor
        occurrence.decided_auto_approved = actor.auto_approved
    elif not already_done:
        # Partial minutes keep the occurrence `scheduled`; HAB-6 only counts decided ones.
        occurrence.state = "scheduled"
        occurrence.decided_at = None
    stamp(actor, habit)
    activity.record(
        actor,
        session,
        "habit",
        habit.id,
        "logged" if done else "progressed",
        f"Logged '{habit.name}' ({occurrence.actual_min}m)",
        {
            "date": day.isoformat(),
            "actual_min": occurrence.actual_min,
            "done": done,
            "streak_current": habit.streak_current,
        },
    )
    jobs.enqueue_replan(session, "habit_change", settings.block_rules.replan_debounce_sec)
    token = undo.register(
        actor,
        session,
        "habit.log",
        {
            "service": "habits.unlog",
            "args": {
                "habit_id": str(habit.id),
                "occurrence": occurrence_snapshot,
                "habit": habit_snapshot,
            },
        },
        f"Logged '{habit.name}'",
    )
    session.flush()
    return habit_out(session, habit, settings), occurrence_out(occurrence), token


def _undo_log(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    """Undo handler: restore the occurrence row and the streak fields it moved."""
    habit = _load(session, UUID(str(args.get("habit_id"))))
    if habit is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The logged habit no longer exists.", 409)
    _restore_occurrence(session, habit, args.get("occurrence", {}))
    _restore_habit(actor, habit, args.get("habit", {}))
    activity.record(actor, session, "habit", habit.id, "log_undone", "Reverted a habit log", {})
    session.flush()


undo.register_handler("habits.unlog", _undo_log)


# --- skip and preview (HAB-6..HAB-8a, HAB-12) -----------------------------------


def _skip_span(habit: Habit, today: date, payload: HabitSkipIn) -> tuple[date, list[date]]:
    """The span end and the still-undecided due dates inside it."""
    until = payload.until if payload.scope == "until" else today
    assert until is not None  # validated by HabitSkipIn
    if until < today:
        raise HabitValidationError(
            "PAST_UNTIL",
            "until cannot be earlier than today.",
            {"until": until.isoformat(), "today": today.isoformat()},
        )
    return until, _due_dates(habit, today, until)


def _pending_dates(
    session: Session, habit: Habit, days: list[date]
) -> list[tuple[date, HabitOccurrence | None]]:
    """Due dates that still need a decision, with their existing row when there is one."""
    rows = {
        row.date: row
        for row in session.scalars(
            select(HabitOccurrence).where(
                HabitOccurrence.habit_id == habit.id, HabitOccurrence.date.in_(days)
            )
        ).all()
    }
    return [
        (day, rows.get(day))
        for day in days
        if rows.get(day) is None or rows[day].state == "scheduled"
    ]


def _simulate_skip(
    habit: Habit, pending: list[tuple[date, HabitOccurrence | None]]
) -> tuple[bool, date | None]:
    """Walk the pendings in order and report whether the streak ends, and when (A7)."""
    skips = habit.consecutive_skips
    for day, _row in pending:
        skips += 1
        if skips >= HABIT_SKIP_BREAK_THRESHOLD:
            return True, day
    return False, None


def _skip_message(
    habit: Habit,
    pending: list[tuple[date, HabitOccurrence | None]],
    ends_on: date | None,
    freed: list[FreedIntervalOut],
    today: date,
) -> str:
    """HAB-8a's exact warning, plus what the freed time enables (HAB-12)."""
    count = len(pending)
    if count == 0:
        return f"'{habit.name}' has nothing left to skip in this span."
    noun = "occurrence" if count == 1 else "occurrences"
    verb = "falls" if count == 1 else "fall"
    if ends_on is not None:
        text = (
            f"{count} {noun} {verb} in this span — this will end your "
            f"{habit.streak_current}-day streak on {ends_on.strftime('%a %d')}."
        )
    else:
        skips_after = habit.consecutive_skips + count
        text = (
            f"{count} {noun} {verb} in this span — your {habit.streak_current}-day streak "
            f"holds ({skips_after}/{HABIT_SKIP_BREAK_THRESHOLD} skips counted)."
        )
    if freed:
        first = freed[0]
        tz = first.start.tzinfo
        start = first.start.astimezone(tz).strftime("%H:%M")
        end = first.end.astimezone(tz).strftime("%H:%M")
        day = (
            "today"
            if first.start.astimezone(tz).date() == today
            else (first.start.astimezone(tz).strftime("%a"))
        )
        text += f" Frees {start}–{end} {day}."
    return text


def _skip_payoff(
    session: Session,
    habit_id: UUID,
    pending: list[tuple[date, HabitOccurrence | None]],
    ends_on: date | None,
    today: date,
) -> str | None:
    """Name the task enabled by skipping, when the pure what-if finds one."""
    if not pending:
        return None
    effective = [
        (day, occurrence) for day, occurrence in pending if ends_on is None or day <= ends_on
    ]
    if not effective:
        return None
    plan_input, _current = snapshot_service.build(session, now())
    habit_input = next((item for item in plan_input.habits if item.id == habit_id), None)
    if habit_input is None:
        return None

    def skip_days(base: PlanInput) -> PlanInput:
        changed_habit = next(item for item in base.habits if item.id == habit_id)
        occurrences = dict(changed_habit.occurrences)
        for day, occurrence in effective:
            existing = occurrences.get(day)
            occurrences[day] = OccurrenceIn(
                date=day,
                state="skipped",
                occurrence_id=(
                    occurrence.id
                    if occurrence is not None
                    else existing.occurrence_id
                    if existing is not None
                    else None
                ),
            )
        return replace(
            base,
            habits=tuple(
                replace(item, occurrences=dict(occurrences)) if item.id == habit_id else item
                for item in base.habits
            ),
        )

    base_output = plan(plan_input)
    changed_input = skip_days(plan_input)
    changed_output = plan(changed_input)
    result = what_if(plan_input, base_output, skip_days)
    for gain in result.gains:
        if gain.first_new_chunk_start is None:
            continue
        start = gain.first_new_chunk_start.astimezone(plan_input.settings.tz)
        day = "today" if start.date() == today else start.strftime("%a")
        return f" → {gain.title} can start {day}."
    released = [
        block
        for block in base_output.blocks
        if block.ref_type == "habit"
        and block.ref_id == habit_id
        and block.occurrence_date in {day for day, _occurrence in effective}
    ]
    previous_task_blocks = [block for block in base_output.blocks if block.ref_type == "task"]
    task_titles = {task.id: task.title for task in plan_input.tasks}
    newly_earlier = [
        block
        for block in changed_output.blocks
        if block.ref_type == "task"
        and any(block.start < old.end and old.start < block.end for old in released)
        and not any(
            old.ref_id == block.ref_id and old.start == block.start and old.end == block.end
            for old in previous_task_blocks
        )
    ]
    if newly_earlier:
        block = min(newly_earlier, key=lambda item: (item.start, item.ref_id.int))
        start = block.start.astimezone(plan_input.settings.tz)
        day = "today" if start.date() == today else start.strftime("%a")
        title = task_titles.get(block.ref_id, block.title)
        return f" → {title} can start {day}."
    return None


def skip_preview(
    session: Session, habit_id: UUID, until: date | None
) -> HabitSkipPreviewOut | None:
    """State the consequence of a pause before the user confirms it (HAB-8a)."""
    habit = _load(session, habit_id)
    if habit is None:
        return None
    settings = get_settings(session)
    today = _today(settings)
    target = until if until is not None else today
    if target < today:
        raise HabitValidationError(
            "PAST_UNTIL",
            "until cannot be earlier than today.",
            {"until": target.isoformat(), "today": today.isoformat()},
        )
    days = _due_dates(habit, today, target)
    pending = _pending_dates(session, habit, days)
    will_end, ends_on = _simulate_skip(habit, pending)
    freed = _freed(session, habit, [day for day, _row in pending])
    message = _skip_message(habit, pending, ends_on, freed, today)
    payoff = _skip_payoff(session, habit.id, pending, ends_on, today)
    return HabitSkipPreviewOut(
        until=target,
        occurrences_in_span=len(pending),
        will_end_streak=will_end,
        ends_on=ends_on,
        streak_now=habit.streak_current,
        frees=freed,
        message=message + payoff if payoff else message,
    )


def skip(
    actor: ActorContext, session: Session, habit_id: UUID, payload: HabitSkipIn
) -> tuple[HabitOut, list[date], list[FreedIntervalOut], str, UndoOut] | None:
    """Mark the span's pending occurrences skipped, stopping once the streak ends (A7)."""
    habit = _load_active(session, habit_id)
    if habit is None:
        return None
    settings = get_settings(session)
    today = _today(settings)
    _until, days = _skip_span(habit, today, payload)
    pending = _pending_dates(session, habit, days)
    if not pending:
        raise HabitValidationError(
            "NOTHING_TO_SKIP",
            "Every due occurrence in this span already has a decision.",
            {"dates": [day.isoformat() for day in days]},
            409,
        )
    freed = _freed(session, habit, [day for day, _row in pending])
    _will_end, ends_on = _simulate_skip(habit, pending)
    message = _skip_message(habit, pending, ends_on, freed, today)
    payoff = _skip_payoff(session, habit.id, pending, ends_on, today)
    if payoff:
        message += payoff
    habit_snapshot = _habit_snapshot(habit)
    batch_id = uuid4()
    decided_at = now()
    skipped: list[date] = []
    snapshots: list[dict[str, Any]] = []
    for day, row in pending:
        if habit.state == "ended":
            # A7: once the streak ends inside the span, later dates stay untouched.
            break
        snapshots.append(_occurrence_snapshot(row, day))
        occurrence = _occurrence_for(session, habit, day)
        streaks.on_skip(habit, occurrence, HABIT_SKIP_BREAK_THRESHOLD, decided_at)
        occurrence.skip_batch_id = batch_id
        occurrence.decided_by = actor.actor
        occurrence.decided_auto_approved = actor.auto_approved
        skipped.append(day)
    released_for_replan = _freed(session, habit, skipped)
    stamp(actor, habit)
    activity.record(
        actor,
        session,
        "habit",
        habit.id,
        "skipped",
        f"Skipped '{habit.name}' for {len(skipped)} occurrence(s)",
        {
            "dates": [day.isoformat() for day in skipped],
            "skip_batch_id": str(batch_id),
            "streak_current": habit.streak_current,
            "ended": habit.state == "ended",
            "consequence": message,
        },
    )
    jobs.enqueue_replan(
        session,
        "habit_change",
        settings.block_rules.replan_debounce_sec,
        [
            {"start": interval.start.isoformat(), "end": interval.end.isoformat()}
            for interval in released_for_replan
        ],
    )
    token = undo.register(
        actor,
        session,
        "habit.skip",
        {
            "service": "habits.unskip",
            "args": {
                "habit_id": str(habit.id),
                "occurrences": snapshots,
                "habit": habit_snapshot,
            },
        },
        f"Skipped '{habit.name}'",
    )
    session.flush()
    return habit_out(session, habit, settings), skipped, freed, message, token


def _undo_skip(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    """Undo handler: reinstate the skipped occurrences and the streak snapshot."""
    habit = _load(session, UUID(str(args.get("habit_id"))))
    if habit is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The skipped habit no longer exists.", 409)
    for snapshot in args.get("occurrences", []) or []:
        _restore_occurrence(session, habit, snapshot)
    _restore_habit(actor, habit, args.get("habit", {}))
    activity.record(actor, session, "habit", habit.id, "skip_undone", "Reverted a habit skip", {})
    session.flush()


undo.register_handler("habits.unskip", _undo_skip)


# --- reactivate (HAB-10) --------------------------------------------------------


def reactivate(
    actor: ActorContext, session: Session, habit_id: UUID, payload: HabitReactivateIn
) -> HabitOut | None:
    """Restart an ended habit at streak 0, keeping every past occurrence (HAB-10)."""
    habit = _load(session, habit_id)
    if habit is None or habit.archived_at is not None:
        return None
    if habit.state != "ended":
        raise HabitValidationError(
            "NOT_ENDED",
            f"'{habit.name}' has not ended, so there is nothing to reactivate.",
            {"habit_id": str(habit.id), "state": habit.state},
            409,
        )
    settings = get_settings(session)
    today = _today(settings)
    active_from = today if payload.start == "today" else today + timedelta(days=1)
    previous_end = habit.ended_at.isoformat() if habit.ended_at else None
    habit.state = "active"
    habit.streak_current = 0
    habit.consecutive_skips = 0
    habit.active_from = active_from
    habit.ended_at = None
    stamp(actor, habit)
    activity.record(
        actor,
        session,
        "habit",
        habit.id,
        "reactivated",
        f"Reactivated '{habit.name}'",
        {"active_from": active_from.isoformat(), "ended_at": previous_end},
    )
    jobs.enqueue_replan(session, "habit_change", settings.block_rules.replan_debounce_sec)
    session.flush()
    return habit_out(session, habit, settings)
