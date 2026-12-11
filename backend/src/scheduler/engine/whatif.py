"""Pure counterfactual planning for previews and lever consequences (§10)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from scheduler.engine.planner import plan
from scheduler.engine.timeutil import IntervalSet
from scheduler.engine.types import Flag, Interval, PlanInput, PlanOutput


@dataclass(frozen=True, slots=True)
class TaskGain:
    task_id: UUID
    title: str
    placed_min_before: int
    placed_min_after: int
    first_new_chunk_start: datetime | None


@dataclass(frozen=True, slots=True)
class WhatIfResult:
    gains: tuple[TaskGain, ...]
    flags_cleared: tuple[Flag, ...]
    flags_added: tuple[Flag, ...]
    freed: tuple[Interval, ...]
    summary: str


def _flag_key(flag: Flag) -> tuple[str, int]:
    return flag.code.value, flag.subject_id.int


def _same_interval(left: Interval, right: Interval) -> bool:
    return left.start.astimezone(UTC) == right.start.astimezone(UTC) and left.end.astimezone(
        UTC
    ) == right.end.astimezone(UTC)


def _new_chunk_start(
    base_out: PlanOutput, changed_out: PlanOutput, task_id: UUID
) -> datetime | None:
    previous = [
        Interval(block.start, block.end)
        for block in base_out.blocks
        if block.ref_type == "task" and block.ref_id == task_id and block.block_kind == "task_chunk"
    ]
    new_starts = [
        block.start
        for block in changed_out.blocks
        if block.ref_type == "task"
        and block.ref_id == task_id
        and block.block_kind == "task_chunk"
        and not any(
            _same_interval(Interval(block.start, block.end), old_interval)
            for old_interval in previous
        )
    ]
    return min(new_starts, key=lambda value: value.astimezone(UTC)) if new_starts else None


def _freed_intervals(base_out: PlanOutput, changed_out: PlanOutput) -> tuple[Interval, ...]:
    occupied_before = IntervalSet(Interval(block.start, block.end) for block in base_out.blocks)
    occupied_after = IntervalSet(Interval(block.start, block.end) for block in changed_out.blocks)
    return tuple(occupied_before.subtract_set(occupied_after).iter())


def _summary(gains: tuple[TaskGain, ...], freed: tuple[Interval, ...], inp: PlanInput) -> str:
    if gains:
        best = gains[0]
        new_start = best.first_new_chunk_start
        delta = best.placed_min_after - best.placed_min_before
        if new_start is not None and delta > 0:
            starts_at = new_start.astimezone(inp.settings.tz).strftime("%a %H:%M")
            return f"{best.title} gains {delta}m; new chunk starts {starts_at}"
        if freed and new_start is not None:
            free_time = freed[0].start.astimezone(inp.settings.tz).strftime("%H:%M")
            starts_at = new_start.astimezone(inp.settings.tz).strftime("%a %H:%M")
            return f"frees {free_time} → {best.title} can start {starts_at}"
        if new_start is not None:
            starts_at = new_start.astimezone(inp.settings.tz).strftime("%a %H:%M")
            return f"{best.title} gains {delta}m; new chunk starts {starts_at}"
        return (
            f"{best.title} gains {delta}m of placed time"
            if delta > 0
            else f"{best.title} changes by {delta}m of placed time"
        )
    if freed:
        free_time = freed[0].start.astimezone(inp.settings.tz).strftime("%a %H:%M")
        return f"frees time from {free_time}"
    return "No task placement changed"


def what_if(
    base_inp: PlanInput,
    base_out: PlanOutput,
    mutate: Callable[[PlanInput], PlanInput],
) -> WhatIfResult:
    """Run one changed input and report its task gains, flag changes, and freed spans."""
    changed_inp = mutate(base_inp)
    changed_out = plan(changed_inp)
    before_results = {result.task_id: result for result in base_out.tasks}
    after_results = {result.task_id: result for result in changed_out.tasks}
    tasks = {task.id: task for task in (*base_inp.tasks, *changed_inp.tasks)}
    gains: list[TaskGain] = []
    for task_id in sorted(set(before_results) | set(after_results), key=lambda value: value.int):
        before = before_results.get(task_id)
        after = after_results.get(task_id)
        placed_before = before.placed_min if before is not None else 0
        placed_after = after.placed_min if after is not None else 0
        new_start = _new_chunk_start(base_out, changed_out, task_id)
        if placed_before == placed_after:
            continue
        task = tasks[task_id]
        gains.append(
            TaskGain(
                task_id=task_id,
                title=task.title,
                placed_min_before=placed_before,
                placed_min_after=placed_after,
                first_new_chunk_start=new_start,
            )
        )
    gains.sort(
        key=lambda gain: (
            -(gain.placed_min_after - gain.placed_min_before),
            gain.task_id.int,
        )
    )
    before_flags = {_flag_key(flag): flag for flag in base_out.flags}
    after_flags = {_flag_key(flag): flag for flag in changed_out.flags}
    flags_cleared = tuple(before_flags[key] for key in sorted(set(before_flags) - set(after_flags)))
    flags_added = tuple(after_flags[key] for key in sorted(set(after_flags) - set(before_flags)))
    freed = _freed_intervals(base_out, changed_out)
    return WhatIfResult(
        gains=tuple(gains),
        flags_cleared=flags_cleared,
        flags_added=flags_added,
        freed=freed,
        summary=_summary(tuple(gains), freed, changed_inp),
    )
