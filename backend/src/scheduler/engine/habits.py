"""Deterministic weekly habit occurrence placement."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from scheduler.engine.occupancy import Occupied
from scheduler.engine.rules import RuleCode, format_title
from scheduler.engine.state import State
from scheduler.engine.timeutil import IntervalSet, ceil_to_grid, floor_to_grid, local_dt
from scheduler.engine.types import Flag, HabitIn, HabitResult, Interval, LogEntry, PlannedBlock


def _ceil_minutes(value: int, granularity: int) -> int:
    quotient, remainder = divmod(value, granularity)
    return quotient * granularity + (granularity if remainder else 0)


def _floor_minutes(value: int, granularity: int) -> int:
    return (value // granularity) * granularity


def _sort_key(habit: HabitIn, day: date) -> tuple[date, int, time, str, int]:
    return (
        day,
        -habit.priority_rank,
        habit.ideal_time or habit.not_before,
        habit.name,
        habit.id.int,
    )


def _fixed_occurrence(st: State, habit: HabitIn, day: date) -> bool:
    occurrence = habit.occurrences.get(day)
    if occurrence is None or occurrence.occurrence_id is None:
        return False
    return any(
        block.ref_type == "habit"
        and block.ref_id == occurrence.occurrence_id
        and block.kind in {"pinned", "frozen"}
        for block in st.inp.fixed
    )


def _best_start(
    free: IntervalSet, length: int, target: datetime, granularity: int
) -> datetime | None:
    candidates: list[datetime] = []
    target_tz = target.tzinfo or UTC
    target_floor = floor_to_grid(target, granularity, target_tz)
    target_ceil = ceil_to_grid(target, granularity, target_tz)
    for interval in free.iter():
        if interval.minutes() < length:
            continue
        interval_tz = interval.start.tzinfo or UTC
        low = ceil_to_grid(interval.start, granularity, interval_tz)
        high = floor_to_grid(
            interval.end.astimezone(UTC) - timedelta(minutes=length),
            granularity,
            interval.end.tzinfo or UTC,
        )
        if low.astimezone(UTC) > high.astimezone(UTC):
            continue
        for rounded in (target_floor, target_ceil):
            instant = rounded.astimezone(UTC)
            start = (
                low
                if instant < low.astimezone(UTC)
                else high
                if instant > high.astimezone(UTC)
                else rounded
            )
            candidates.append(start)
    if not candidates:
        return None
    target_utc = target.astimezone(UTC)
    return min(
        candidates,
        key=lambda start: (abs((start.astimezone(UTC) - target_utc).total_seconds()), start),
    )


def _compression_key(interval: Interval, target: datetime) -> tuple[int, float, datetime]:
    target_utc = target.astimezone(UTC)
    start = interval.start.astimezone(UTC)
    end = interval.end.astimezone(UTC)
    distance = (
        0.0
        if start <= target_utc <= end
        else min(abs((start - target_utc).total_seconds()), abs((end - target_utc).total_seconds()))
    )
    return (-interval.minutes(), distance, interval.start)


def _record(
    st: State,
    habit: HabitIn,
    day: date,
    start: datetime,
    length: int,
    ideal: int,
    rule: RuleCode,
) -> None:
    end = (start.astimezone(UTC) + timedelta(minutes=length)).astimezone(start.tzinfo)
    compressed = ideal - length
    block = PlannedBlock(
        group_key=f"habit:{habit.id}:{day.isoformat()}",
        block_kind="habit",
        ref_type="habit",
        ref_id=habit.id,
        occurrence_date=day,
        start=start,
        end=end,
        title=habit.name,
        rule=rule,
        why=("Habit placed in its available window",),
        meta={"compressed_min": compressed} if compressed else {},
    )
    st.planned_blocks.append(block)
    st.occupancy.add(
        Occupied(
            interval=Interval(start, end),
            buffer_after_min=0,
            kind="habit",
            rank_key="habits",
            ref=("habit", habit.id),
            title=habit.name,
        )
    )
    st.habit_results.append(
        HabitResult(habit_id=habit.id, date=day, planned_min=length, compressed_min=compressed)
    )
    if rule == RuleCode.HABIT_MOVED:
        detail = format_title(rule, habit=habit.name, time=start.strftime("%H:%M"))
    elif rule == RuleCode.HABIT_FIT_COMPRESSED:
        detail = format_title(rule, habit=habit.name, n=length, ideal=ideal)
    else:
        detail = ""
    st.log.append(
        LogEntry(
            rule=rule,
            subject_type="habit",
            subject_id=habit.id,
            title=habit.name,
            detail=detail,
            effect={"start": start.isoformat(), "end": end.isoformat(), "planned_min": length},
        )
    )


def _no_room(st: State, habit: HabitIn, day: date, ideal: int, minimum: int) -> None:
    detail = format_title(RuleCode.HABIT_NO_ROOM, habit=habit.name, date=day.isoformat())
    st.flags.append(
        Flag(
            code=RuleCode.HABIT_NO_ROOM,
            subject_type="habit",
            subject_id=habit.id,
            title=habit.name,
            detail=detail,
            needed_min=minimum,
            placed_min=0,
        )
    )
    st.log.append(
        LogEntry(
            rule=RuleCode.HABIT_NO_ROOM,
            subject_type="habit",
            subject_id=habit.id,
            title=habit.name,
            detail=detail,
            effect={"date": day.isoformat(), "ideal_min": ideal, "minimum_min": minimum},
        )
    )
    st.habit_results.append(
        HabitResult(habit_id=habit.id, date=day, planned_min=None, compressed_min=0)
    )


def place_habits(st: State) -> None:
    """Place active weekly occurrences in their local windows, then compress if allowed."""
    settings = st.inp.settings
    grid = settings.slot_granularity_min
    occurrences: list[tuple[date, HabitIn]] = []
    for habit in st.inp.habits:
        if habit.state != "active":
            continue
        for day in st.frames.days:
            if day.isoweekday() not in habit.weekdays or day < habit.active_from:
                continue
            occurrence = habit.occurrences.get(day)
            if occurrence is not None and occurrence.state in {"done", "skipped", "missed"}:
                continue
            if _fixed_occurrence(st, habit, day):
                continue
            occurrences.append((day, habit))
    occurrences.sort(key=lambda item: _sort_key(item[1], item[0]))

    for day, habit in occurrences:
        ideal = _ceil_minutes(habit.ideal_min, grid)
        minimum = _ceil_minutes(habit.min_min, grid)
        window_start = local_dt(day, habit.not_before, settings.tz)
        window_end = local_dt(day, habit.not_after, settings.tz)
        if window_end <= window_start:
            _no_room(st, habit, day, ideal, minimum)
            continue
        start = max(window_start.astimezone(UTC), st.frames.window_start.astimezone(UTC))
        start_local = start.astimezone(settings.tz)
        if start_local.astimezone(UTC) >= window_end.astimezone(UTC):
            continue
        window = Interval(start_local, window_end)
        free = IntervalSet([window]).subtract_set(st.occupancy.blocked())
        target = local_dt(day, habit.ideal_time or habit.not_before, settings.tz)
        selected = _best_start(free, ideal, target, grid)
        if selected is not None:
            rule = (
                RuleCode.HABIT_PLACED
                if selected.astimezone(UTC) == target.astimezone(UTC)
                else RuleCode.HABIT_MOVED
            )
            _record(st, habit, day, selected, ideal, ideal, rule)
            continue

        if habit.compressible:
            free_intervals = list(free.iter())
            if free_intervals:
                longest = min(
                    free_intervals, key=lambda interval: _compression_key(interval, target)
                )
                length = min(_floor_minutes(longest.minutes(), grid), ideal)
                if length >= minimum:
                    selected = _best_start(IntervalSet([longest]), length, target, grid)
                    if selected is not None:
                        _record(
                            st, habit, day, selected, length, ideal, RuleCode.HABIT_FIT_COMPRESSED
                        )
                        continue
        _no_room(st, habit, day, ideal, minimum)
