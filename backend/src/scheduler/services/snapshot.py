"""Build a deterministic engine input from the current database state (BE-13)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from scheduler.engine import (
    CurrentBlock,
    FixedBlock,
    HabitIn,
    Interval,
    Meeting,
    OccurrenceIn,
    PlanInput,
    TaskIn,
)
from scheduler.engine import (
    DayOverride as EngineDayOverride,
)
from scheduler.engine import (
    PrayerDay as EnginePrayerDay,
)
from scheduler.engine.timeutil import local_date
from scheduler.models import (
    OWNER_ID,
    Calendar,
    DayOverride,
    ExternalEvent,
    Habit,
    HabitOccurrence,
    Placement,
    PrayerInstance,
    Subtask,
    Task,
    TaskDependency,
)
from scheduler.seed import defaults as D
from scheduler.services import prayers as prayers_service
from scheduler.services.settings import AppSettings, engine_settings, get_settings


class SnapshotError(ValueError):
    """Stored rows cannot be represented without guessing an engine value."""


def _rank_map(settings: AppSettings, kind: str) -> dict[str, int | None]:
    result: dict[str, int | None] = {}
    for item in settings.vocabulary:
        if item.kind != kind:
            continue
        rank = item.meta.get("rank")
        result[item.key] = rank if item.enabled and type(rank) is int else None
    return result


def _split_map(settings: AppSettings) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in settings.vocabulary:
        if item.kind != "split_mode" or not item.enabled:
            continue
        behaviour = item.meta.get("behaviour")
        if behaviour not in {"atomic", "subtasks", "auto"}:
            raise SnapshotError(f"Split mode '{item.key}' has no supported behaviour.")
        result[item.key] = behaviour
    return result


def _local_bounds(settings: AppSettings, instant: datetime) -> tuple[date, list[date], datetime]:
    tz = ZoneInfo(settings.general.timezone)
    today = local_date(instant, tz)
    count = settings.block_rules.planning_window_days + D.PRAYER_SNAPSHOT_BUFFER_DAYS
    dates = [today + timedelta(days=offset) for offset in range(count)]
    end = datetime.combine(dates[-1] + timedelta(days=1), time.min, tzinfo=tz)
    return today, dates, end


def _meetings(
    session: Session, settings: AppSettings, start: datetime, end: datetime
) -> list[Meeting]:
    query = (
        select(ExternalEvent)
        .join(Calendar, Calendar.id == ExternalEvent.calendar_id)
        .where(
            Calendar.user_id == OWNER_ID,
            Calendar.enabled.is_(True),
            Calendar.read_meetings.is_(True),
            Calendar.treat_as_busy.is_(True),
            ExternalEvent.cancelled.is_(False),
            ExternalEvent.transparency == "opaque",
            ExternalEvent.response_status.is_distinct_from("declined"),
            ExternalEvent.start_at < end,
            ExternalEvent.end_at > start,
        )
        .order_by(ExternalEvent.start_at, ExternalEvent.id)
    )
    if not settings.calendars.all_day_events_busy:
        query = query.where(ExternalEvent.all_day.is_(False))
    rows = session.scalars(query).all()
    return [
        Meeting(id=str(row.id), start=row.start_at, end=row.end_at, summary=row.summary)
        for row in rows
    ]


def _prayers(
    session: Session,
    dates: list[date],
) -> list[EnginePrayerDay]:
    rows_by_day = prayers_service.ensure_instances(session, dates)
    return [
        EnginePrayerDay(
            instance_id=row.id,
            date=row.date,
            name=row.name,
            anchor=row.anchor_at,
            window_start=row.window_start,
            window_end=row.window_end,
            state=row.state,
            prayed_at=row.prayed_at,
            drift_flag=row.drift_flag,
            drift_min=row.drift_min,
        )
        for day in dates
        for row in rows_by_day[day]
    ]


def _habits(
    session: Session, dates: list[date], priority_ranks: dict[str, int | None]
) -> list[HabitIn]:
    habits = session.scalars(
        select(Habit)
        .where(
            Habit.user_id == OWNER_ID,
            Habit.state == "active",
            Habit.archived_at.is_(None),
            Habit.active_from <= dates[-1],
        )
        .order_by(Habit.id)
    ).all()
    ids = [habit.id for habit in habits]
    occurrences = (
        session.scalars(
            select(HabitOccurrence)
            .where(
                HabitOccurrence.habit_id.in_(ids),
                HabitOccurrence.date >= dates[0],
                HabitOccurrence.date <= dates[-1],
            )
            .order_by(HabitOccurrence.date, HabitOccurrence.habit_id, HabitOccurrence.id)
        ).all()
        if ids
        else []
    )
    by_habit: dict[Any, dict[date, OccurrenceIn]] = defaultdict(dict)
    for occurrence in occurrences:
        by_habit[occurrence.habit_id][occurrence.date] = OccurrenceIn(
            date=occurrence.date,
            state=occurrence.state,
            occurrence_id=occurrence.id,
        )
    result: list[HabitIn] = []
    for habit in habits:
        rank = priority_ranks.get(habit.priority_key)
        if rank is None:
            raise SnapshotError(
                f"Active habit '{habit.name}' refers to priority '{habit.priority_key}' "
                "without an enabled numeric rank."
            )
        day_occurrences = by_habit[habit.id]
        for day in dates:
            if day >= habit.active_from and day.isoweekday() in habit.weekdays:
                day_occurrences.setdefault(
                    day,
                    OccurrenceIn(date=day, state="scheduled", occurrence_id=None),
                )
        result.append(
            HabitIn(
                id=habit.id,
                name=habit.name,
                weekdays=frozenset(habit.weekdays),
                ideal_min=habit.ideal_min,
                min_min=habit.min_min,
                not_before=habit.not_before,
                not_after=habit.not_after,
                ideal_time=habit.ideal_time,
                priority_rank=rank,
                compressible=habit.compressible,
                active_from=habit.active_from,
                state=habit.state,
                occurrences=dict(sorted(day_occurrences.items())),
            )
        )
    return result


def _tasks(
    session: Session,
    priority_ranks: dict[str, int | None],
    split_behaviours: dict[str, str],
    default_effort: str,
) -> list[TaskIn]:
    tasks = session.scalars(
        select(Task)
        .where(Task.user_id == OWNER_ID, Task.archived_at.is_(None))
        .order_by(Task.created_at, Task.id)
    ).all()
    ids = [task.id for task in tasks]
    dependencies_by_task: dict[Any, list[Any]] = defaultdict(list)
    if ids:
        for edge in session.scalars(
            select(TaskDependency)
            .where(TaskDependency.task_id.in_(ids))
            .order_by(TaskDependency.task_id, TaskDependency.depends_on_task_id)
        ):
            dependencies_by_task[edge.task_id].append(edge.depends_on_task_id)
    subtasks_by_task: dict[Any, list[Subtask]] = defaultdict(list)
    if ids:
        for subtask in session.scalars(
            select(Subtask)
            .where(Subtask.task_id.in_(ids), Subtask.dropped.is_(False))
            .order_by(Subtask.task_id, Subtask.sort, Subtask.id)
        ):
            subtasks_by_task[subtask.task_id].append(subtask)
    state_by_id = {task.id: task.state for task in tasks}
    split_map = split_behaviours
    result: list[TaskIn] = []
    for task in tasks:
        split_behaviour = split_map.get(task.split_key)
        if split_behaviour is None:
            raise SnapshotError(
                f"Task '{task.title}' refers to unknown split mode '{task.split_key}'."
            )
        deps = tuple(dependencies_by_task[task.id])
        remaining = max(0, task.est_min - task.logged_min) if task.est_min is not None else None
        units = tuple(
            subtask.weight_min for subtask in subtasks_by_task[task.id] if not subtask.done
        )
        result.append(
            TaskIn(
                id=task.id,
                title=task.title,
                state=task.state,
                remaining_min=remaining,
                priority_rank=priority_ranks.get(task.priority_key)
                if task.priority_key is not None
                else None,
                has_calendar=task.calendar_id is not None,
                deadline=task.deadline,
                effort_key=task.effort_key or default_effort,
                split_behaviour=split_behaviour,
                unit_minutes=units,
                min_chunk_min=task.min_chunk_min,
                deferred_until=task.deferred_until,
                depends_on=deps,
                done_dependency_ids=frozenset(
                    dependency_id
                    for dependency_id in deps
                    if state_by_id.get(dependency_id) == "done"
                ),
                previously_flagged=task.flag_code is not None,
                created_at=task.created_at,
                archived=False,
            )
        )
    return result


def _current_and_fixed(
    session: Session,
    now: datetime,
    window_end: datetime,
    settings: AppSettings,
    dates: list[date],
) -> tuple[list[FixedBlock], list[CurrentBlock]]:
    tz = ZoneInfo(settings.general.timezone)
    window_start = datetime.combine(dates[0], time.min, tzinfo=tz)
    placements = session.scalars(
        select(Placement)
        .where(
            Placement.user_id == OWNER_ID,
            Placement.status == "active",
            Placement.start_at < window_end,
            Placement.end_at > window_start,
            or_(Placement.pinned.is_(True), Placement.owner == "engine"),
        )
        .order_by(Placement.start_at, Placement.id)
    ).all()
    task_ids = {item.ref_id for item in placements if item.ref_type == "task"}
    prayer_ids = {item.ref_id for item in placements if item.ref_type == "prayer"}
    occurrence_ids = {item.ref_id for item in placements if item.ref_type == "habit"}
    tasks = (
        {item.id: item for item in session.scalars(select(Task).where(Task.id.in_(task_ids))).all()}
        if task_ids
        else {}
    )
    prayers = (
        {
            item.id: item
            for item in session.scalars(
                select(PrayerInstance).where(PrayerInstance.id.in_(prayer_ids))
            ).all()
        }
        if prayer_ids
        else {}
    )
    occurrence_rows = (
        session.scalars(select(HabitOccurrence).where(HabitOccurrence.id.in_(occurrence_ids))).all()
        if occurrence_ids
        else []
    )
    occurrence_map = {item.id: item for item in occurrence_rows}
    habit_ids = {item.habit_id for item in occurrence_rows}
    habits = (
        {
            item.id: item
            for item in session.scalars(select(Habit).where(Habit.id.in_(habit_ids))).all()
        }
        if habit_ids
        else {}
    )
    calendars = (
        {
            item.id: item.google_calendar_id
            for item in session.scalars(
                select(Calendar).where(Calendar.id.in_({row.calendar_id for row in placements}))
            ).all()
        }
        if placements
        else {}
    )

    fixed: list[FixedBlock] = []
    current: list[CurrentBlock] = []
    for placement in placements:
        habit_occurrence = (
            occurrence_map.get(placement.ref_id) if placement.ref_type == "habit" else None
        )
        habit = habits.get(habit_occurrence.habit_id) if habit_occurrence is not None else None
        prayer = prayers.get(placement.ref_id) if placement.ref_type == "prayer" else None
        if placement.ref_type == "task":
            task = tasks.get(placement.ref_id)
            title = task.title if task is not None else ""
            effort_key = task.effort_key if task is not None else None
            group_key = f"task:{placement.ref_id}"
        elif placement.ref_type == "habit" and habit_occurrence is not None and habit is not None:
            title = habit.name
            effort_key = None
            group_key = f"habit:{habit.id}:{habit_occurrence.date.isoformat()}"
        elif placement.ref_type == "prayer" and prayer is not None:
            title = prayer.name.capitalize()
            effort_key = None
            group_key = f"prayer:{prayer.date.isoformat()}:{prayer.name}"
        else:
            continue

        frozen = placement.owner == "engine" and placement.start_at < now
        if placement.pinned or frozen:
            fixed.append(
                FixedBlock(
                    placement_id=placement.id,
                    kind="pinned" if placement.pinned else "frozen",
                    ref_type=placement.ref_type,
                    ref_id=placement.ref_id,
                    block_kind=placement.kind,
                    start=placement.start_at,
                    end=placement.end_at,
                    effort_key=effort_key,
                    title=title,
                )
            )
        elif placement.owner == "engine" and placement.start_at >= now:
            current.append(
                CurrentBlock(
                    placement_id=placement.id,
                    ref_type=placement.ref_type,
                    ref_id=placement.ref_id,
                    group_key=group_key,
                    block_kind=placement.kind,
                    start=placement.start_at,
                    end=placement.end_at,
                    calendar_hint=calendars.get(placement.calendar_id),
                    title=title,
                )
            )
    return fixed, current


def build(
    session: Session,
    instant: datetime,
    released: tuple[Interval, ...] = (),
) -> tuple[PlanInput, list[CurrentBlock]]:
    """Build engine input plus the unchanged current list used by the diff."""
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise SnapshotError("Snapshot time must include a timezone.")
    settings = get_settings(session)
    today, dates, end = _local_bounds(settings, instant)
    priorities = _rank_map(settings, "priority")
    plan_input = PlanInput(
        now=instant,
        settings=engine_settings(settings),
        day_overrides=tuple(
            EngineDayOverride(
                date=row.date,
                earliest_block=row.earliest_block,
                latest_block_end=row.latest_block_end,
            )
            for row in session.scalars(
                select(DayOverride)
                .where(
                    DayOverride.user_id == OWNER_ID,
                    DayOverride.date >= today,
                    DayOverride.date <= dates[-1],
                )
                .order_by(DayOverride.date)
            ).all()
        ),
        meetings=tuple(
            _meetings(
                session,
                settings,
                datetime.combine(today, time.min, tzinfo=ZoneInfo(settings.general.timezone)),
                end,
            )
        ),
        prayers=tuple(_prayers(session, dates)),
        fixed=(),
        habits=tuple(_habits(session, dates, priorities)),
        tasks=tuple(
            _tasks(
                session,
                priorities,
                _split_map(settings),
                settings.task_defaults.effort_key,
            )
        ),
        hints=(),
        released=released,
    )
    fixed, current = _current_and_fixed(session, instant, end, settings, dates)
    plan_input = PlanInput(
        now=plan_input.now,
        settings=plan_input.settings,
        day_overrides=plan_input.day_overrides,
        meetings=plan_input.meetings,
        prayers=plan_input.prayers,
        fixed=tuple(fixed),
        habits=plan_input.habits,
        tasks=plan_input.tasks,
        hints=tuple(current),
        released=plan_input.released,
    )
    return plan_input, current
