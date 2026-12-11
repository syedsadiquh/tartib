"""Build relevant detail bullets for task placements (03-engine §6.12)."""

from __future__ import annotations

from datetime import UTC, timedelta

from scheduler.engine.rules import RuleCode
from scheduler.engine.state import State
from scheduler.engine.types import PlannedBlock, TaskIn


def _task_for(st: State, block: PlannedBlock) -> TaskIn | None:
    return next((task for task in st.inp.tasks if task.id == block.ref_id), None)


def _adjacent_prayers(st: State, block: PlannedBlock) -> list[str]:
    start = block.start.astimezone(UTC)
    end = block.end.astimezone(UTC)
    adjacent = [
        item
        for item in st.occupancy.items
        if item.ref[0] == "prayer"
        and (
            item.interval.end.astimezone(UTC) == start or item.interval.start.astimezone(UTC) == end
        )
    ]
    adjacent.sort(key=lambda item: (item.interval.start.astimezone(UTC), item.ref[1].int))
    return [
        f"{item.title} {item.interval.start.astimezone(st.inp.settings.tz).strftime('%H:%M')}"
        for item in adjacent
    ]


def _office_reason(st: State, task: TaskIn, block: PlannedBlock) -> str | None:
    precedence = st.inp.settings.precedence
    if precedence.index("office_hours") >= precedence.index("tasks"):
        return None
    if st.inp.settings.office_allowed_by_effort.get(task.effort_key, False):
        return None
    day = block.start.astimezone(st.inp.settings.tz).date()
    office = st.frames.office_for(day)
    if office is None:
        return None
    hours = f"{office.start.strftime('%H:%M')}–{office.end.strftime('%H:%M')}"
    return f"{task.effort_key.title()} effort → kept out of office hours {hours}"


def build_why(st: State) -> None:
    """Append only the task-placement explanations whose conditions apply."""
    settings = st.inp.settings
    tasks = {task.id: task for task in st.inp.tasks}
    for index, block in enumerate(st.planned_blocks):
        if block.ref_type != "task" or block.block_kind != "task_chunk":
            continue
        task = tasks.get(block.ref_id)
        if task is None:
            continue
        reasons = list(block.why)
        office = _office_reason(st, task, block)
        if office is not None:
            reasons.append(office)
        prayers = _adjacent_prayers(st, block)
        if prayers:
            reasons.append(f"Prayers are hard blocks → {', '.join(prayers)}")
        if block.meta.get("chunk_count", 1) > 1:
            minimum = task.min_chunk_min or settings.min_chunk_min
            total = task.remaining_min or 0
            if task.split_behaviour == "subtasks":
                amount = f"{len(task.unit_minutes)} subtasks"
            else:
                amount = f"{total}m split into {block.meta['chunk_count']} units"
            reasons.append(f"Min chunk {minimum}m → {amount}")
        buffer_min = settings.buffers_by_effort.get(task.effort_key, 0)
        if buffer_min > 0:
            reasons.append(f"Buffer {buffer_min}m after {task.effort_key.title()} work")
        if task.deadline is not None:
            deadline = task.deadline.astimezone(settings.tz)
            reasons.append(f"Deadline {deadline.strftime('%a %d %H:%M')}")
        if task.depends_on:
            dependency_id = next(
                (
                    dependency
                    for dependency in task.depends_on
                    if dependency not in task.done_dependency_ids
                ),
                None,
            )
            dependency = tasks.get(dependency_id) if dependency_id is not None else None
            dependency_blocks = [
                item
                for item in st.planned_blocks
                if item.ref_type == "task"
                and item.ref_id == dependency_id
                and item.block_kind == "task_chunk"
            ]
            if dependency is not None and dependency_blocks:
                last = max(dependency_blocks, key=lambda item: item.end.astimezone(UTC))
                buffer = settings.buffers_by_effort.get(dependency.effort_key, 0)
                ready = (last.end.astimezone(UTC) + timedelta(minutes=buffer)).astimezone(
                    settings.tz
                )
                reasons.append(
                    f"Depends on {dependency.title} → after {ready.strftime('%a %H:%M')}"
                )
        if block.rule == RuleCode.TASK_KEPT_SLOT:
            reasons.append("Kept its previous slot")
        unique_reasons = tuple(dict.fromkeys(reasons))
        if unique_reasons != block.why:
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
                why=unique_reasons,
                meta=block.meta,
            )
