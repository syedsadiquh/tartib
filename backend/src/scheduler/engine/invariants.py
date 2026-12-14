"""Post-run invariants (03-engine §7), checked after each complete plan.

:func:`check` is called by the planner on every run and raises a typed error for
any output that breaks the engine's guarantees.
:class:`EngineInvariantError` is the only exception type the engine may raise for a
broken guarantee: the service turns it into a ``system``-category engine-log entry
and refuses to apply the plan.
"""

from __future__ import annotations

from datetime import UTC
from typing import NoReturn

from scheduler.engine.frames import build_frames
from scheduler.engine.timeutil import ceil_to_grid
from scheduler.engine.types import Interval, PlanInput, PlanOutput


class EngineInvariantError(RuntimeError):
    """A guarantee of §7 was violated — the plan must not be applied."""

    code: str
    detail: str

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def check(out: PlanOutput, inp: PlanInput) -> None:
    """Raise the first deterministic violation of the engine's placement guarantees."""
    settings = inp.settings
    ranks = {key: rank for rank, key in enumerate(settings.precedence)}
    tasks = {task.id: task for task in inp.tasks}
    habits = {habit.id: habit for habit in inp.habits}
    frames = build_frames(inp)
    blocks = sorted(
        out.blocks,
        key=lambda block: (block.start.astimezone(UTC), block.group_key, block.ref_id.int),
    )

    for index, block in enumerate(blocks):
        for other in blocks[index + 1 :]:
            if Interval(block.start, block.end).overlaps(Interval(other.start, other.end)):
                _fail("INV_BLOCK_OVERLAP", f"{block.group_key} overlaps {other.group_key}")

    now_ceil = ceil_to_grid(inp.now, settings.slot_granularity_min, settings.tz)
    for block in blocks:
        interval = Interval(block.start, block.end)
        for fixed in inp.fixed:
            fixed_interval = Interval(fixed.start, fixed.end)
            if fixed.kind == "frozen" and interval.overlaps(fixed_interval):
                _fail(
                    "INV_FROZEN_OVERLAP", f"{block.group_key} overlaps frozen {fixed.placement_id}"
                )
            if fixed.kind == "pinned" and interval.overlaps(fixed_interval):
                category = {"task": "tasks", "habit": "habits", "prayer": "prayers"}.get(
                    block.ref_type
                )
                if category is not None and ranks[category] > ranks["pinned"]:
                    _fail(
                        "INV_PINNED_PRECEDENCE",
                        f"{block.group_key} overlaps higher-ranked pinned {fixed.placement_id}",
                    )

        if block.ref_type == "task" and block.block_kind == "task_chunk":
            task = tasks.get(block.ref_id)
            if task is None:
                _fail("INV_UNKNOWN_TASK", f"{block.group_key} references a missing task")
            for meeting in inp.meetings:
                if interval.overlaps(Interval(meeting.start, meeting.end)):
                    _fail(
                        "INV_TASK_PROTECTED_OVERLAP",
                        f"{block.group_key} overlaps meeting {meeting.id}",
                    )
            prayer_intervals = [
                Interval(other.start, other.end)
                for other in blocks
                if other.ref_type == "prayer" and other.block_kind in {"prayer", "qada"}
            ]
            prayer_intervals.extend(
                Interval(fixed.start, fixed.end)
                for fixed in inp.fixed
                if fixed.ref_type == "prayer" and fixed.block_kind in {"prayer", "qada"}
            )
            if any(interval.overlaps(other) for other in prayer_intervals):
                _fail("INV_TASK_PROTECTED_OVERLAP", f"{block.group_key} overlaps prayer or qada")

            minimum = task.min_chunk_min or settings.min_chunk_min
            length = (block.end.astimezone(UTC) - block.start.astimezone(UTC)).total_seconds() / 60
            if length < minimum:
                chunks = [
                    item
                    for item in blocks
                    if item.ref_type == "task"
                    and item.block_kind == "task_chunk"
                    and item.ref_id == task.id
                ]
                result = next((item for item in out.tasks if item.task_id == task.id), None)
                whole_short_task = (
                    task.remaining_min is not None
                    and task.remaining_min < minimum
                    and len(chunks) == 1
                    and result is not None
                    and result.placed_min == task.remaining_min
                )
                if not whole_short_task:
                    _fail(
                        "INV_TASK_CHUNK_TOO_SHORT", f"{block.group_key} is below {minimum} minutes"
                    )

            office_intervals = [
                office
                for day in frames.days
                if (office := frames.office_for(day)) is not None and interval.overlaps(office)
            ]
            if (
                ranks["office_hours"] < ranks["tasks"]
                and not settings.office_allowed_by_effort.get(task.effort_key, False)
                and office_intervals
            ):
                _fail("INV_OFFICE_GATE", f"{block.group_key} enters disallowed office hours")

            if task.deadline is not None:
                overflow = bool(block.meta.get("overflow"))
                if overflow and block.start.astimezone(UTC) < task.deadline.astimezone(UTC):
                    _fail(
                        "INV_OVERFLOW_BEFORE_DEADLINE",
                        f"{block.group_key} starts before its deadline",
                    )
                if not overflow and block.end.astimezone(UTC) > task.deadline.astimezone(UTC):
                    _fail("INV_TASK_AFTER_DEADLINE", f"{block.group_key} ends after its deadline")

        if block.ref_type == "habit" and block.block_kind == "habit":
            habit = habits.get(block.ref_id)
            if habit is None:
                _fail("INV_UNKNOWN_HABIT", f"{block.group_key} references a missing habit")
            length = Interval(block.start, block.end).minutes()
            if length < habit.min_min or length > habit.ideal_min:
                _fail(
                    "INV_HABIT_LENGTH",
                    f"{block.group_key} has {length} minutes outside "
                    f"[{habit.min_min}, {habit.ideal_min}]",
                )

        if block.block_kind == "qada":
            prayer = next((item for item in inp.prayers if item.instance_id == block.ref_id), None)
            isha = next(
                (
                    item
                    for item in inp.prayers
                    if prayer is not None and item.name == "isha" and item.date == prayer.date
                ),
                None,
            )
            if isha is not None:
                isha_block = next(
                    (
                        item
                        for item in blocks
                        if item.ref_type == "prayer"
                        and item.ref_id == isha.instance_id
                        and item.block_kind == "prayer"
                    ),
                    None,
                )
                fixed_isha = next(
                    (
                        item
                        for item in inp.fixed
                        if item.ref_type == "prayer" and item.ref_id == isha.instance_id
                    ),
                    None,
                )
                isha_end = (
                    isha_block.end
                    if isha_block is not None
                    else fixed_isha.end
                    if fixed_isha is not None
                    else isha.window_end
                )
                if block.start.astimezone(UTC) < isha_end.astimezone(UTC):
                    _fail("INV_QADA_BEFORE_ISHA", f"{block.group_key} starts before Isha ends")

        if block.ref_type in {"task", "habit"}:
            for value, edge in ((block.start, "start"), (block.end, "end")):
                rounded = ceil_to_grid(value, settings.slot_granularity_min, settings.tz)
                if rounded.astimezone(UTC) != value.astimezone(UTC):
                    _fail("INV_BLOCK_OFF_GRID", f"{block.group_key} {edge} is off the slot grid")
        if block.start.astimezone(UTC) < now_ceil.astimezone(UTC):
            _fail("INV_BLOCK_IN_PAST", f"{block.group_key} starts before now_ceil")

    result_ids = [result.task_id for result in out.tasks]
    if len(result_ids) != len(set(result_ids)):
        _fail("INV_DUPLICATE_TASK_RESULT", "a task appears more than once in results")
    expected = {
        task.id
        for task in inp.tasks
        if not task.archived and task.state not in {"done", "skipped", "backlog"}
    }
    missing = sorted(expected - set(result_ids), key=lambda value: value.int)
    if missing:
        _fail("INV_TASK_RESULT_MISSING", f"eligible tasks missing results: {missing}")


def _fail(code: str, detail: str) -> NoReturn:
    raise EngineInvariantError(code, detail)
