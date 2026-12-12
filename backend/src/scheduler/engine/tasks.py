"""Deadline-aware task chunk placement with buffers, hints, and overflow."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from scheduler.engine.chunking import merge_units, next_chunk
from scheduler.engine.frames import task_allowed
from scheduler.engine.occupancy import Occupied
from scheduler.engine.ordering import order_tasks
from scheduler.engine.rules import RuleCode, format_title
from scheduler.engine.state import State
from scheduler.engine.timeutil import IntervalSet, ceil_to_grid, daterange, local_date, local_dt
from scheduler.engine.types import Flag, Interval, LogEntry, PlannedBlock, TaskIn, TaskResult


def _ceil_minutes(value: int, granularity: int) -> int:
    quotient, remainder = divmod(value, granularity)
    return quotient * granularity + (granularity if remainder else 0)


def _blocked_interval(item: Occupied) -> Interval:
    end = (item.interval.end.astimezone(UTC) + timedelta(minutes=item.buffer_after_min)).astimezone(
        item.interval.end.tzinfo
    )
    return Interval(item.interval.start, end)


def _add_minutes(value: datetime, minutes: int) -> datetime:
    return (value.astimezone(UTC) + timedelta(minutes=minutes)).astimezone(value.tzinfo)


def _fixed_work(st: State, task: TaskIn) -> int:
    now = st.inp.now.astimezone(UTC)
    worked = 0
    for block in st.inp.fixed:
        if block.ref_type != "task" or block.ref_id != task.id or block.block_kind != "task_chunk":
            continue
        start = block.start.astimezone(UTC)
        end = block.end.astimezone(UTC)
        if block.kind == "frozen" and end > now:
            worked += int((end - max(start, now)).total_seconds() // 60)
        elif block.kind == "pinned" and start >= now:
            worked += int((end - start).total_seconds() // 60)
    return worked


def _max_datetime(left: datetime, right: datetime) -> datetime:
    return left if left.astimezone(UTC) >= right.astimezone(UTC) else right


def _dependency_chain(task: TaskIn, tasks: dict[UUID, TaskIn]) -> tuple[UUID, ...]:
    found: set[UUID] = set()
    pending = [dep for dep in task.depends_on if dep not in task.done_dependency_ids]
    while pending:
        dependency = pending.pop()
        if dependency in found:
            continue
        found.add(dependency)
        dep_task = tasks.get(dependency)
        if dep_task is not None:
            pending.extend(
                dep for dep in dep_task.depends_on if dep not in dep_task.done_dependency_ids
            )
    return tuple(sorted(found, key=lambda value: value.int))


def _record_dependency_block(
    st: State, task: TaskIn, chain: tuple[UUID, ...], tasks: dict[UUID, TaskIn]
) -> None:
    names = [
        tasks[dependency].title if dependency in tasks else str(dependency) for dependency in chain
    ]
    detail = format_title(
        RuleCode.TASK_BLOCKED_DEPENDENCY,
        task=task.title,
        dep=" → ".join(names) if names else "incomplete dependency",
    )
    st.flags.append(
        Flag(
            code=RuleCode.TASK_BLOCKED_DEPENDENCY,
            subject_type="task",
            subject_id=task.id,
            title=task.title,
            detail=detail,
            needed_min=task.remaining_min,
            placed_min=0,
            short_min=task.remaining_min,
            deadline=task.deadline,
            blocked_by=chain,
        )
    )
    st.log.append(
        LogEntry(
            rule=RuleCode.TASK_BLOCKED_DEPENDENCY,
            subject_type="task",
            subject_id=task.id,
            title=task.title,
            detail=detail,
            effect={"blocked_by": [str(dep) for dep in chain]},
        )
    )
    st.task_results.append(
        TaskResult(
            task_id=task.id, status="blocked", placed_min=0, short_min=task.remaining_min or 0
        )
    )


def _ready_at(st: State, task: TaskIn, task_by_id: dict[UUID, TaskIn]) -> datetime | None:
    ready_at = st.frames.window_start
    results = {result.task_id: result for result in st.task_results}
    for dependency in task.depends_on:
        if dependency in task.done_dependency_ids:
            continue
        result = results.get(dependency)
        if result is None or result.status != "placed":
            _record_dependency_block(st, task, _dependency_chain(task, task_by_id), task_by_id)
            return None
        blocks = [item for item in st.occupancy.items if item.ref == ("task", dependency)]
        if blocks:
            last_ready = max(_blocked_interval(item).end for item in blocks)
            ready_at = _max_datetime(ready_at, last_ready)
    return ready_at


def _bounds(st: State, task: TaskIn, ready_at: datetime) -> tuple[datetime, datetime]:
    settings = st.inp.settings
    earliest = _max_datetime(st.frames.window_start, ready_at)
    if task.deferred_until is not None:
        earliest = _max_datetime(earliest, local_dt(task.deferred_until, time.min, settings.tz))
    latest = task.deadline or st.frames.window_end
    if latest.astimezone(UTC) > st.frames.window_end.astimezone(UTC):
        latest = st.frames.window_end
    return earliest.astimezone(settings.tz), latest.astimezone(settings.tz)


def _free_intervals(
    st: State,
    task: TaskIn,
    day: date,
    earliest: datetime,
    latest: datetime,
    *,
    ignore_pinned: bool = False,
) -> IntervalSet:
    allowed = task_allowed(st.inp, st.frames, day, task.effort_key)
    clipped = IntervalSet()
    lower = earliest.astimezone(UTC)
    upper = latest.astimezone(UTC)
    if lower >= upper:
        return clipped
    bound = Interval(earliest, latest)
    for interval in allowed.iter():
        intersection = interval.intersect(bound)
        if intersection is not None:
            clipped.add(intersection)
    if ignore_pinned:
        blockers = IntervalSet(
            _blocked_interval(item) for item in st.occupancy.items if item.rank_key != "pinned"
        )
    else:
        # The cached union: one build per occupancy change instead of one per day.
        blockers = st.occupancy.blocked()
    return clipped.subtract_set(blockers)


def _ends_at_occupied(st: State, interval: Interval) -> bool:
    end = interval.end.astimezone(UTC)
    return any(item.interval.start.astimezone(UTC) == end for item in st.occupancy.items)


def _buffer(st: State, task: TaskIn) -> int:
    return st.inp.settings.buffers_by_effort.get(task.effort_key, 0)


def _chunk(
    st: State,
    task: TaskIn,
    needed: int,
    usable: int,
    units: list[int],
) -> int | None:
    return next_chunk(
        needed,
        usable,
        minimum=(
            task.min_chunk_min if task.min_chunk_min is not None else st.inp.settings.min_chunk_min
        ),
        maximum=st.inp.settings.max_chunk_min,
        granularity=st.inp.settings.slot_granularity_min,
        behaviour=task.split_behaviour,
        units=units,
    )


def _valid_slot(
    st: State,
    task: TaskIn,
    day: date,
    interval: Interval,
    earliest: datetime,
    latest: datetime,
    buffer_min: int,
    available: Interval | None = None,
) -> bool:
    if interval.start.astimezone(UTC) < earliest.astimezone(UTC) or interval.end.astimezone(
        UTC
    ) > latest.astimezone(UTC):
        return False
    if ceil_to_grid(
        interval.start,
        st.inp.settings.slot_granularity_min,
        st.inp.settings.tz,
    ).astimezone(UTC) != interval.start.astimezone(UTC) or ceil_to_grid(
        interval.end,
        st.inp.settings.slot_granularity_min,
        st.inp.settings.tz,
    ).astimezone(UTC) != interval.end.astimezone(UTC):
        return False
    if available is None:
        free = _free_intervals(st, task, day, earliest, latest)
        if not any(candidate.contains(interval) for candidate in free.iter()):
            return False
    elif not available.contains(interval):
        return False
    if buffer_min:
        buffer_interval = Interval(interval.end, _add_minutes(interval.end, buffer_min))
        if any(_blocked_interval(item).overlaps(buffer_interval) for item in st.occupancy.items):
            return False
    return True


def _consume_units(units: list[int], chunk: int) -> list[int]:
    remaining = list(units)
    consumed = chunk
    while consumed and remaining:
        unit = remaining.pop(0)
        consumed -= unit
    return remaining


def _record_chunk(
    st: State,
    task: TaskIn,
    interval: Interval,
    buffer_min: int,
    rule: RuleCode,
    *,
    overflow: bool = False,
) -> PlannedBlock:
    block = PlannedBlock(
        group_key=f"task:{task.id}",
        block_kind="task_chunk",
        ref_type="task",
        ref_id=task.id,
        occurrence_date=None,
        start=interval.start,
        end=interval.end,
        title=task.title,
        rule=rule,
        why=("Placed in free calendar time",),
        meta={"overflow": True} if overflow else {},
    )
    st.planned_blocks.append(block)
    st.occupancy.add(
        Occupied(
            interval=interval,
            buffer_after_min=buffer_min,
            kind="task_chunk",
            rank_key="tasks",
            ref=("task", task.id),
            title=task.title,
        )
    )
    detail = format_title(
        rule,
        task=task.title,
        day=interval.start.strftime("%a"),
        time=interval.start.strftime("%H:%M"),
        n=interval.minutes(),
    )
    st.log.append(
        LogEntry(
            rule=rule,
            subject_type="task",
            subject_id=task.id,
            title=task.title,
            detail=detail,
            effect={
                "start": interval.start.isoformat(),
                "end": interval.end.isoformat(),
                "overflow": overflow,
            },
        )
    )
    return block


def _place_interval(
    st: State,
    task: TaskIn,
    interval: Interval,
    earliest: datetime,
    latest: datetime,
    *,
    overflow: bool,
    rule: RuleCode,
    available: Interval | None = None,
) -> bool:
    buffer_min = _buffer(st, task)
    day = local_date(interval.start, st.inp.settings.tz)
    if not _valid_slot(st, task, day, interval, earliest, latest, buffer_min, available):
        return False
    _record_chunk(st, task, interval, buffer_min, rule, overflow=overflow)
    return True


def _try_hints(
    st: State,
    task: TaskIn,
    needed: int,
    units: list[int],
    earliest: datetime,
    latest: datetime,
    *,
    overflow: bool = False,
) -> tuple[int, list[int]]:
    for hint in sorted(
        (hint for hint in st.inp.hints if hint.ref_type == "task" and hint.ref_id == task.id),
        key=lambda hint: (hint.start.astimezone(UTC), hint.end.astimezone(UTC)),
    ):
        if needed <= 0:
            break
        if hint.block_kind != "task_chunk":
            continue
        start = hint.start
        end = min(
            hint.end.astimezone(UTC),
            _add_minutes(start, needed).astimezone(UTC),
        ).astimezone(hint.end.tzinfo)
        if end.astimezone(UTC) <= start.astimezone(UTC):
            continue
        interval = Interval(start, end)
        length = interval.minutes()
        if _chunk(st, task, needed, length, units) != length:
            continue
        day = local_date(start, st.inp.settings.tz)
        if not _valid_slot(st, task, day, interval, earliest, latest, _buffer(st, task)):
            continue
        _record_chunk(
            st,
            task,
            interval,
            _buffer(st, task),
            RuleCode.TASK_OVERFLOW if overflow else RuleCode.TASK_KEPT_SLOT,
            overflow=overflow,
        )
        needed -= length
        if task.split_behaviour == "subtasks":
            units = _consume_units(units, length)
    return needed, units


def _search(
    st: State,
    task: TaskIn,
    needed: int,
    units: list[int],
    earliest: datetime,
    latest: datetime,
    *,
    overflow: bool = False,
) -> tuple[int, list[int]]:
    if earliest.astimezone(UTC) >= latest.astimezone(UTC):
        return needed, units
    settings = st.inp.settings
    grid = settings.slot_granularity_min
    buffer_min = _buffer(st, task)
    days = list(daterange(local_date(earliest, settings.tz), local_date(latest, settings.tz)))
    deadline_first = settings.placement_order == "deadline_first"
    if deadline_first:
        days.reverse()
    for day in days:
        while needed > 0:
            free = _free_intervals(st, task, day, earliest, latest)
            intervals = list(free.iter())
            if deadline_first:
                intervals.reverse()
            placed = False
            for interval in intervals:
                usable = (
                    interval.minutes() - buffer_min
                    if _ends_at_occupied(st, interval)
                    else interval.minutes()
                )
                chunk = _chunk(st, task, needed, max(0, usable), units)
                if chunk is None:
                    continue
                if deadline_first:
                    buffer_inside = buffer_min if _ends_at_occupied(st, interval) else 0
                    end = (
                        interval.end.astimezone(UTC) - timedelta(minutes=buffer_inside)
                    ).astimezone(interval.end.tzinfo)
                    start = (end.astimezone(UTC) - timedelta(minutes=chunk)).astimezone(end.tzinfo)
                else:
                    start = ceil_to_grid(interval.start, grid, settings.tz)
                    end = _add_minutes(start, chunk)
                block_interval = Interval(start, end)
                if not _place_interval(
                    st,
                    task,
                    block_interval,
                    earliest,
                    latest,
                    overflow=overflow,
                    rule=(
                        RuleCode.TASK_OVERFLOW
                        if overflow
                        else RuleCode.TASK_PLACED_EARLIER_DAY
                        if task.deadline is not None
                        and local_date(block_interval.start, settings.tz)
                        < local_date(task.deadline, settings.tz)
                        else RuleCode.TASK_PLACED
                    ),
                    available=interval,
                ):
                    continue
                needed -= chunk
                if task.split_behaviour == "subtasks":
                    units = _consume_units(units, chunk)
                placed = True
                break
            if not placed:
                break
        if needed <= 0:
            break
    return needed, units


def _has_pinned_relief(
    st: State,
    task: TaskIn,
    needed: int,
    units: list[int],
    earliest: datetime,
    latest: datetime,
) -> tuple[UUID, ...]:
    settings = st.inp.settings
    for day in daterange(local_date(earliest, settings.tz), local_date(latest, settings.tz)):
        free = _free_intervals(st, task, day, earliest, latest, ignore_pinned=True)
        for interval in free.iter():
            usable = interval.minutes()
            chunk = _chunk(st, task, needed, usable, units)
            if chunk is None:
                continue
            start = ceil_to_grid(interval.start, settings.slot_granularity_min, settings.tz)
            candidate = Interval(start, _add_minutes(start, chunk))
            buffer_interval = Interval(
                candidate.end, _add_minutes(candidate.end, _buffer(st, task))
            )
            blockers = [
                item
                for item in st.occupancy.items
                if item.rank_key == "pinned"
                and (
                    _blocked_interval(item).overlaps(candidate)
                    or _blocked_interval(item).overlaps(buffer_interval)
                )
                and item.placement_id is not None
            ]
            if blockers:
                return tuple(
                    sorted(
                        {item.placement_id for item in blockers if item.placement_id},
                        key=lambda value: value.int,
                    )
                )
    return ()


def _flag(
    st: State,
    task: TaskIn,
    code: RuleCode,
    needed: int,
    placed: int,
    short: int,
    *,
    earliest: datetime,
    latest: datetime,
    available_before_shrink: int,
    shrink_gained: int = 0,
    blocked_by: tuple[UUID, ...] = (),
) -> None:
    if code == RuleCode.TASK_PARTIAL_FLAGGED:
        detail = format_title(
            RuleCode.TASK_PARTIAL_FLAGGED, task=task.title, placed=placed, short=short
        )
    elif code == RuleCode.TASK_ATOMIC_NO_FIT:
        detail = format_title(code, task=task.title, n=needed)
    elif code == RuleCode.TASK_BLOCKED_PINNED:
        blockers = [item.title for item in st.occupancy.items if item.placement_id in blocked_by]
        detail = format_title(code, task=task.title, title=", ".join(blockers))
    elif (
        code == RuleCode.TASK_NO_SLOT
        and task.deadline is not None
        and task.deadline.astimezone(UTC) < st.inp.now.astimezone(UTC)
    ):
        detail = f"{task.title} could not be placed: deadline already passed"
    else:
        detail = format_title(code, task=task.title)
    levers: list[str] = []
    if task.deadline is not None:
        levers.append("push_deadline")
    planned_habit = any(
        block.ref_type == "habit"
        and block.block_kind == "habit"
        and block.start.astimezone(UTC) >= earliest.astimezone(UTC)
        and block.start.astimezone(UTC) < latest.astimezone(UTC)
        for block in st.planned_blocks
    )
    pinned_habit = any(
        block.kind == "pinned"
        and block.ref_type == "habit"
        and block.start.astimezone(UTC) >= earliest.astimezone(UTC)
        and block.start.astimezone(UTC) < latest.astimezone(UTC)
        for block in st.inp.fixed
    )
    if planned_habit or pinned_habit:
        levers.append("skip_habit")
    levers.append("make_time")
    if task.unit_minutes:
        levers.append("reduce_task")
    st.flags.append(
        Flag(
            code=code,
            subject_type="task",
            subject_id=task.id,
            title=task.title,
            detail=detail,
            needed_min=needed,
            placed_min=placed,
            available_before_shrink_min=available_before_shrink,
            shrink_gained_min=shrink_gained,
            short_min=short,
            deadline=task.deadline,
            levers=tuple(levers),
            blocked_by=blocked_by,
        )
    )
    st.log.append(
        LogEntry(
            rule=code,
            subject_type="task",
            subject_id=task.id,
            title=task.title,
            detail=detail,
            effect={"needed_min": needed, "placed_min": placed, "short_min": short},
        )
    )


def _finalize_chunks(st: State, task: TaskIn) -> None:
    indices = [
        index
        for index, block in enumerate(st.planned_blocks)
        if block.ref_type == "task" and block.ref_id == task.id and block.block_kind == "task_chunk"
    ]
    indices.sort(
        key=lambda index: (
            st.planned_blocks[index].start.astimezone(UTC),
            st.planned_blocks[index].group_key,
        )
    )
    count = len(indices)
    for chunk_index, index in enumerate(indices, start=1):
        block = st.planned_blocks[index]
        st.planned_blocks[index] = PlannedBlock(
            group_key=block.group_key,
            block_kind=block.block_kind,
            ref_type=block.ref_type,
            ref_id=block.ref_id,
            occurrence_date=block.occurrence_date,
            start=block.start,
            end=block.end,
            title=block.title,
            rule=block.rule,
            why=block.why,
            meta={**block.meta, "chunk_index": chunk_index, "chunk_count": count},
        )


def _record_result(st: State, task: TaskIn, status: str, placed: int, short: int) -> None:
    st.task_results.append(
        TaskResult(task_id=task.id, status=status, placed_min=placed, short_min=short)
    )


def _remove_task_chunks(st: State, task: TaskIn) -> None:
    chunks = [
        block
        for block in st.planned_blocks
        if block.ref_type == "task" and block.ref_id == task.id and block.block_kind == "task_chunk"
    ]
    st.planned_blocks[:] = [block for block in st.planned_blocks if block not in chunks]
    for block in chunks:
        st.occupancy.remove(("task", task.id), Interval(block.start, block.end))


def place_tasks(st: State) -> None:
    """Order and place eligible tasks, shrinking habits only to meet deadlines."""
    ordered = order_tasks(st)
    task_by_id = {task.id: task for task in st.inp.tasks}
    settings = st.inp.settings
    grid = settings.slot_granularity_min
    for task in ordered:
        ready_at = _ready_at(st, task, task_by_id)
        if ready_at is None:
            continue
        earliest, latest = _bounds(st, task, ready_at)
        fixed_work = _fixed_work(st, task)
        raw_need = max(0, (task.remaining_min or 0) - fixed_work)
        needed = _ceil_minutes(raw_need, grid)
        if needed <= 0:
            _record_result(st, task, "placed", task.remaining_min or 0, 0)
            continue
        initial_need = needed
        units = merge_units(list(task.unit_minutes), task.min_chunk_min or settings.min_chunk_min)
        needed, units = _try_hints(st, task, needed, units, earliest, latest)
        before_deadline_placed = initial_need - needed
        if needed > 0:
            needed, units = _search(st, task, needed, units, earliest, latest, overflow=False)
            before_deadline_placed = initial_need - needed
        available_before_shrink = fixed_work + before_deadline_placed
        shrink_gained = 0
        if (
            needed > 0
            and task.deadline is not None
            and earliest.astimezone(UTC) < latest.astimezone(UTC)
        ):
            before_shrink = needed
            from scheduler.engine.shrink import shrink_for

            needed = shrink_for(st, task, needed, units, earliest, latest)
            shrink_gained = before_shrink - needed
            before_deadline_placed += shrink_gained
        shortfall = needed
        pinned_blockers: tuple[UUID, ...] = ()
        if needed > 0 and before_deadline_placed == 0:
            pinned_blockers = _has_pinned_relief(st, task, needed, units, earliest, latest)
        if task.split_behaviour == "atomic" and needed > 0:
            _remove_task_chunks(st, task)
            _flag(
                st,
                task,
                RuleCode.TASK_ATOMIC_NO_FIT,
                initial_need,
                fixed_work,
                initial_need,
                earliest=earliest,
                latest=latest,
                available_before_shrink=fixed_work,
                shrink_gained=shrink_gained,
            )
            _record_result(st, task, "unplaced", fixed_work, initial_need)
            continue
        if shortfall > 0:
            if before_deadline_placed:
                flag_code = RuleCode.TASK_PARTIAL_FLAGGED
            elif pinned_blockers:
                flag_code = RuleCode.TASK_BLOCKED_PINNED
            else:
                flag_code = RuleCode.TASK_NO_SLOT
            _flag(
                st,
                task,
                flag_code,
                initial_need,
                fixed_work + before_deadline_placed,
                shortfall,
                earliest=earliest,
                latest=latest,
                available_before_shrink=available_before_shrink,
                shrink_gained=shrink_gained,
                blocked_by=pinned_blockers,
            )
            if task.deadline is not None and task.deadline.astimezone(
                UTC
            ) < st.frames.window_end.astimezone(UTC):
                overflow_earliest = _max_datetime(earliest, task.deadline)
                overflow_latest = st.frames.window_end
                overflow_remaining, units = _try_hints(
                    st,
                    task,
                    shortfall,
                    units,
                    overflow_earliest,
                    overflow_latest,
                    overflow=True,
                )
                if overflow_remaining > 0:
                    overflow_remaining, units = _search(
                        st,
                        task,
                        overflow_remaining,
                        units,
                        overflow_earliest,
                        overflow_latest,
                        overflow=True,
                    )
        final_placed = fixed_work + sum(
            Interval(block.start, block.end).minutes()
            for block in st.planned_blocks
            if block.ref_type == "task"
            and block.ref_id == task.id
            and block.block_kind == "task_chunk"
        )
        if shortfall == 0:
            _record_result(st, task, "placed", final_placed, 0)
        else:
            status = "partial" if final_placed > fixed_work else "unplaced"
            _record_result(st, task, status, final_placed, shortfall)
        _finalize_chunks(st, task)
