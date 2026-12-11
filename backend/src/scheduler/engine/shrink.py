"""Minimal task-driven habit shrinking after ordinary task search fails."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from scheduler.engine.frames import task_allowed
from scheduler.engine.occupancy import Occupied
from scheduler.engine.rules import RuleCode, format_title
from scheduler.engine.state import State
from scheduler.engine.tasks import (
    _add_minutes,
    _blocked_interval,
    _buffer,
    _chunk,
    _record_chunk,
)
from scheduler.engine.timeutil import IntervalSet, ceil_to_grid, floor_to_grid, local_date
from scheduler.engine.types import HabitIn, Interval, LogEntry, PlannedBlock, TaskIn


def _habit_input(st: State, block: PlannedBlock) -> HabitIn | None:
    return next((habit for habit in st.inp.habits if habit.id == block.ref_id), None)


def _same_interval(left: Interval, right: Interval) -> bool:
    return left.start.astimezone(UTC) == right.start.astimezone(UTC) and left.end.astimezone(
        UTC
    ) == right.end.astimezone(UTC)


def _free_after_shrink(
    st: State,
    task: TaskIn,
    habit_block: PlannedBlock,
    shortened: Interval,
    earliest: datetime,
    latest: datetime,
) -> IntervalSet:
    day = habit_block.occurrence_date
    if day is None:
        return IntervalSet()
    lower = earliest.astimezone(UTC)
    upper = latest.astimezone(UTC)
    if lower >= upper:
        return IntervalSet()
    bound = Interval(earliest, latest)
    allowed = task_allowed(st.inp, st.frames, day, task.effort_key)
    candidates = IntervalSet(
        intersection
        for interval in allowed.iter()
        if (intersection := interval.intersect(bound)) is not None
    )
    old_interval = Interval(habit_block.start, habit_block.end)
    blockers = IntervalSet(
        _blocked_interval(item)
        for item in st.occupancy.items
        if not (
            item.ref == ("habit", habit_block.ref_id)
            and _same_interval(item.interval, old_interval)
        )
    )
    blockers.add(shortened)
    return candidates.subtract_set(blockers)


def _ends_at_occupied_after_shrink(
    st: State,
    habit_block: PlannedBlock,
    shortened: Interval,
    interval: Interval,
) -> bool:
    end = interval.end.astimezone(UTC)
    if shortened.start.astimezone(UTC) == end:
        return True
    return any(
        item.interval.start.astimezone(UTC) == end
        and not (
            item.ref == ("habit", habit_block.ref_id)
            and _same_interval(item.interval, Interval(habit_block.start, habit_block.end))
        )
        for item in st.occupancy.items
    )


def _candidate_chunk(
    st: State,
    task: TaskIn,
    habit_block: PlannedBlock,
    shortened: Interval,
    point: datetime,
    side: str,
    needed: int,
    units: list[int],
    earliest: datetime,
    latest: datetime,
) -> tuple[int, Interval] | None:
    free = _free_after_shrink(st, task, habit_block, shortened, earliest, latest)
    buffer_min = _buffer(st, task)
    granularity = st.inp.settings.slot_granularity_min
    for interval in free.iter():
        if side == "tail":
            if interval.start.astimezone(UTC) != point.astimezone(UTC):
                continue
        elif interval.end.astimezone(UTC) != point.astimezone(UTC):
            continue
        usable = interval.minutes()
        if _ends_at_occupied_after_shrink(st, habit_block, shortened, interval):
            usable -= buffer_min
        chunk = _chunk(st, task, needed, max(0, usable), units)
        if chunk is None:
            continue
        if side == "tail":
            start = ceil_to_grid(interval.start, granularity, st.inp.settings.tz)
            end = _add_minutes(start, chunk)
        else:
            end = floor_to_grid(
                interval.end.astimezone(UTC) - timedelta(minutes=buffer_min),
                granularity,
                st.inp.settings.tz,
            )
            start = (end.astimezone(UTC) - timedelta(minutes=chunk)).astimezone(end.tzinfo)
        candidate = Interval(start, end)
        if not interval.contains(candidate):
            continue
        if buffer_min:
            buffer_span = Interval(candidate.end, _add_minutes(candidate.end, buffer_min))
            if any(
                _blocked_interval(item).overlaps(buffer_span)
                for item in st.occupancy.items
                if not (
                    item.ref == ("habit", habit_block.ref_id)
                    and _same_interval(item.interval, Interval(habit_block.start, habit_block.end))
                )
            ):
                continue
        return chunk, candidate
    return None


def _trial_side(
    st: State,
    task: TaskIn,
    habit_block: PlannedBlock,
    needed: int,
    units: list[int],
    earliest: datetime,
    latest: datetime,
    side: str,
    flex: int,
) -> tuple[int, int, Interval] | None:
    old = Interval(habit_block.start, habit_block.end)
    point = (
        (old.end.astimezone(UTC) - timedelta(minutes=flex)).astimezone(old.end.tzinfo)
        if side == "tail"
        else (old.start.astimezone(UTC) + timedelta(minutes=flex)).astimezone(old.start.tzinfo)
    )
    shortened = Interval(old.start, point) if side == "tail" else Interval(point, old.end)
    full = _candidate_chunk(
        st, task, habit_block, shortened, point, side, needed, units, earliest, latest
    )
    if full is None:
        return None
    max_chunk, _ = full
    habit = _habit_input(st, habit_block)
    if habit is None:
        return None
    for shrink_min in range(
        st.inp.settings.slot_granularity_min,
        flex + st.inp.settings.slot_granularity_min,
        st.inp.settings.slot_granularity_min,
    ):
        point = (
            (old.end.astimezone(UTC) - timedelta(minutes=shrink_min)).astimezone(old.end.tzinfo)
            if side == "tail"
            else (old.start.astimezone(UTC) + timedelta(minutes=shrink_min)).astimezone(
                old.start.tzinfo
            )
        )
        shortened = Interval(old.start, point) if side == "tail" else Interval(point, old.end)
        candidate = _candidate_chunk(
            st, task, habit_block, shortened, point, side, needed, units, earliest, latest
        )
        if candidate is not None and candidate[0] == max_chunk:
            return max_chunk, shrink_min, candidate[1]
    return None


def _apply_shrink(
    st: State,
    task: TaskIn,
    habit_block: PlannedBlock,
    habit: HabitIn,
    side: str,
    shrink_min: int,
    task_interval: Interval,
    needed_before: int,
    chunk: int,
) -> None:
    old = Interval(habit_block.start, habit_block.end)
    new_start = habit_block.start if side == "tail" else _add_minutes(habit_block.start, shrink_min)
    new_end = _add_minutes(habit_block.end, -shrink_min) if side == "tail" else habit_block.end
    new_interval = Interval(new_start, new_end)
    granularity = st.inp.settings.slot_granularity_min
    ideal = (
        (habit.ideal_min + granularity - (habit.ideal_min % granularity))
        if habit.ideal_min % granularity
        else habit.ideal_min
    )
    new_length = new_interval.minutes()
    compressed = ideal - new_length
    st.occupancy.remove(("habit", habit.id), old)
    st.occupancy.add(
        Occupied(
            interval=new_interval,
            buffer_after_min=0,
            kind="habit",
            rank_key="habits",
            ref=("habit", habit.id),
            title=habit.name,
        )
    )
    block_index = st.planned_blocks.index(habit_block)
    st.planned_blocks[block_index] = replace(
        habit_block,
        start=new_start,
        end=new_end,
        meta={
            **habit_block.meta,
            "compressed_min": compressed,
            "compressed_from": ideal,
            "shrunk_for_task_id": str(task.id),
        },
    )
    for index, result in enumerate(st.habit_results):
        if result.habit_id == habit.id and result.date == habit_block.occurrence_date:
            st.habit_results[index] = replace(
                result,
                planned_min=new_length,
                compressed_min=compressed,
            )
            break
    detail = format_title(
        RuleCode.HABIT_SHRUNK_FOR_TASK,
        habit=habit.name,
        n=shrink_min,
        more=needed_before,
    )
    st.log.append(
        LogEntry(
            rule=RuleCode.HABIT_SHRUNK_FOR_TASK,
            subject_type="habit",
            subject_id=habit.id,
            title=habit.name,
            detail=detail,
            effect={
                "task_id": str(task.id),
                "gave_min": shrink_min,
                "wanted_min": needed_before,
                "floor_min": habit.min_min,
                "side": side,
            },
        )
    )
    if new_length <= habit.min_min:
        held_detail = format_title(
            RuleCode.HABIT_HELD_AT_FLOOR,
            habit=habit.name,
            min=habit.min_min,
        )
        st.log.append(
            LogEntry(
                rule=RuleCode.HABIT_HELD_AT_FLOOR,
                subject_type="habit",
                subject_id=habit.id,
                title=habit.name,
                detail=held_detail,
                effect={"task_id": str(task.id), "floor_min": habit.min_min},
            )
        )
    task_rule = (
        RuleCode.TASK_PLACED_EARLIER_DAY
        if task.deadline is not None
        and local_date(task_interval.start, st.inp.settings.tz)
        < local_date(task.deadline, st.inp.settings.tz)
        else RuleCode.TASK_PLACED
    )
    _record_chunk(st, task, task_interval, _buffer(st, task), task_rule)


def _log_hard_habit_blockers(
    st: State,
    task: TaskIn,
    needed: int,
    units: list[int],
    earliest: datetime,
    latest: datetime,
) -> None:
    for block in st.planned_blocks:
        if block.ref_type != "habit" or block.block_kind != "habit":
            continue
        habit = _habit_input(st, block)
        if habit is None or habit.compressible:
            continue
        if block.end.astimezone(UTC) < earliest.astimezone(UTC) or block.start.astimezone(
            UTC
        ) > latest.astimezone(UTC):
            continue
        old_interval = Interval(block.start, block.end)
        day = block.occurrence_date
        if day is None:
            continue
        allowed = task_allowed(st.inp, st.frames, day, task.effort_key)
        bound = Interval(earliest, latest)
        free = IntervalSet(
            intersection
            for interval in allowed.iter()
            if (intersection := interval.intersect(bound)) is not None
        )
        blockers = IntervalSet(
            _blocked_interval(item)
            for item in st.occupancy.items
            if not (item.ref == ("habit", habit.id) and _same_interval(item.interval, old_interval))
        )
        free.subtract_set(blockers)
        if any(
            _chunk(st, task, needed, interval.minutes(), units) is not None
            and (
                interval.start.astimezone(UTC)
                <= block.start.astimezone(UTC)
                <= interval.end.astimezone(UTC)
                or interval.start.astimezone(UTC)
                <= block.end.astimezone(UTC)
                <= interval.end.astimezone(UTC)
            )
            for interval in free.iter()
        ):
            detail = format_title(RuleCode.HABIT_HARD_NOT_COMPRESSED, habit=habit.name)
            st.log.append(
                LogEntry(
                    rule=RuleCode.HABIT_HARD_NOT_COMPRESSED,
                    subject_type="habit",
                    subject_id=habit.id,
                    title=habit.name,
                    detail=detail,
                    effect={"task_id": str(task.id)},
                )
            )


def shrink_for(
    st: State,
    task: TaskIn,
    needed: int,
    units: list[int],
    earliest: datetime,
    latest: datetime,
) -> int:
    """Shrink eligible placed habits minimally and place one task chunk per shrink."""
    settings = st.inp.settings
    candidates: list[tuple[PlannedBlock, HabitIn]] = []
    for block in st.planned_blocks:
        if block.ref_type != "habit" or block.block_kind != "habit":
            continue
        habit = _habit_input(st, block)
        if habit is None or not habit.compressible:
            continue
        if block.end.astimezone(UTC) - block.start.astimezone(UTC) <= timedelta(
            minutes=habit.min_min
        ):
            continue
        if block.start.astimezone(UTC) < earliest.astimezone(UTC) or block.end.astimezone(
            UTC
        ) > latest.astimezone(UTC):
            continue
        candidates.append((block, habit))
    candidates.sort(
        key=lambda pair: (
            pair[1].priority_rank,
            -pair[0].start.astimezone(UTC).timestamp(),
            pair[1].id.int,
        )
    )
    for block, habit in candidates:
        if needed <= 0:
            break
        grid = settings.slot_granularity_min
        current_length = Interval(block.start, block.end).minutes()
        minimum = (
            (habit.min_min + grid - (habit.min_min % grid))
            if habit.min_min % grid
            else habit.min_min
        )
        flex = current_length - minimum
        if flex <= 0:
            continue
        best: tuple[tuple[int, int, bool], str, int, Interval] | None = None
        for side in ("tail", "head"):
            trial = _trial_side(st, task, block, needed, units, earliest, latest, side, flex)
            if trial is None:
                continue
            chunk, shrink_min, task_interval = trial
            rank = (chunk, -shrink_min, side == "tail")
            if best is None or rank > best[0]:
                best = (rank, side, shrink_min, task_interval)
        if best is None:
            continue
        (_, side, shrink_min, task_interval) = best
        chunk = best[0][0]
        needed_before = needed
        _apply_shrink(
            st,
            task,
            block,
            habit,
            side,
            shrink_min,
            task_interval,
            needed_before,
            chunk,
        )
        needed -= chunk
        if task.split_behaviour == "subtasks":
            from scheduler.engine.tasks import _consume_units

            units = _consume_units(units, chunk)
    if needed > 0:
        _log_hard_habit_blockers(st, task, needed, units, earliest, latest)
    return needed
