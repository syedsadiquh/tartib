"""Task eligibility gates and stable dependency-aware processing order."""

from __future__ import annotations

import heapq
from datetime import UTC, datetime
from uuid import UUID

from scheduler.engine.rules import RuleCode, format_title
from scheduler.engine.state import State
from scheduler.engine.types import Flag, LogEntry, TaskIn, TaskResult


def _sort_key(task: TaskIn) -> tuple[int, datetime, int, datetime, UUID]:
    deadline = (
        task.deadline.astimezone(UTC)
        if task.deadline is not None
        else datetime.max.replace(tzinfo=UTC)
    )
    return (
        0 if task.previously_flagged else 1,
        deadline,
        -(task.priority_rank or 0),
        task.created_at.astimezone(UTC),
        task.id,
    )


def _record_result(st: State, task: TaskIn, status: str) -> None:
    remaining = task.remaining_min or 0
    st.task_results.append(
        TaskResult(task_id=task.id, status=status, placed_min=0, short_min=remaining)
    )


def _flag_task(
    st: State,
    task: TaskIn,
    code: RuleCode,
    detail: str,
    *,
    blocked_by: tuple[UUID, ...] = (),
) -> None:
    st.flags.append(
        Flag(
            code=code,
            subject_type="task",
            subject_id=task.id,
            title=task.title,
            detail=detail,
            needed_min=task.remaining_min,
            placed_min=0,
            short_min=task.remaining_min,
            deadline=task.deadline,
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
            effect={"blocked_by": [str(dep) for dep in blocked_by]},
        )
    )
    _record_result(st, task, "blocked")


def _dependency_chain(task: TaskIn, tasks: dict[UUID, TaskIn]) -> tuple[UUID, ...]:
    found: set[UUID] = set()
    pending = [dep for dep in task.depends_on if dep not in task.done_dependency_ids]
    while pending:
        dependency = pending.pop()
        if dependency in found:
            continue
        found.add(dependency)
        dependency_task = tasks.get(dependency)
        if dependency_task is not None:
            pending.extend(
                dep
                for dep in dependency_task.depends_on
                if dep not in dependency_task.done_dependency_ids and dep not in found
            )
    return tuple(sorted(found, key=lambda dependency: dependency.int))


def _block_on_dependencies(
    st: State,
    task: TaskIn,
    tasks: dict[UUID, TaskIn],
) -> None:
    chain = _dependency_chain(task, tasks)
    names = [tasks[dep].title if dep in tasks else str(dep) for dep in chain]
    detail = format_title(
        RuleCode.TASK_BLOCKED_DEPENDENCY,
        task=task.title,
        dep=" → ".join(names) if names else "incomplete dependency",
    )
    _flag_task(st, task, RuleCode.TASK_BLOCKED_DEPENDENCY, detail, blocked_by=chain)


def order_tasks(st: State) -> list[TaskIn]:
    """Record task gates, then return eligible tasks in stable topological order."""
    inp = st.inp
    tasks = {task.id: task for task in inp.tasks}
    eligible: dict[UUID, TaskIn] = {}
    gate_blocked: set[UUID] = set()
    for task in inp.tasks:
        if task.archived or task.state in {"done", "skipped", "backlog"}:
            _record_result(st, task, "skipped_state")
            continue
        if task.remaining_min is None or task.priority_rank is None:
            missing = []
            if task.remaining_min is None:
                missing.append("estimate")
            if task.priority_rank is None:
                missing.append("priority")
            detail = format_title(
                RuleCode.TASK_BLOCKED_MISSING_FIELDS,
                task=task.title,
                fields=" and ".join(missing),
            )
            _flag_task(st, task, RuleCode.TASK_BLOCKED_MISSING_FIELDS, detail)
            gate_blocked.add(task.id)
            continue
        if not task.has_calendar:
            detail = format_title(RuleCode.TASK_BLOCKED_NO_CALENDAR, task=task.title)
            _flag_task(st, task, RuleCode.TASK_BLOCKED_NO_CALENDAR, detail)
            gate_blocked.add(task.id)
            continue
        if task.remaining_min <= 0:
            _record_result(st, task, "skipped_state")
            continue
        if task.deferred_until is not None and task.deferred_until > st.frames.days[-1]:
            detail = format_title(RuleCode.TASK_DEFERRED, task=task.title)
            st.log.append(
                LogEntry(
                    rule=RuleCode.TASK_DEFERRED,
                    subject_type="task",
                    subject_id=task.id,
                    title=task.title,
                    detail=detail,
                    effect={"deferred_until": task.deferred_until.isoformat()},
                )
            )
            _record_result(st, task, "deferred")
            continue
        eligible[task.id] = task

    unresolved = {
        task_id
        for task_id, task in eligible.items()
        if any(
            dependency not in task.done_dependency_ids and dependency not in eligible
            for dependency in task.depends_on
        )
    }
    unresolved.update(gate_blocked)
    while True:
        newly_blocked = {
            task_id
            for task_id, task in eligible.items()
            if task_id not in unresolved
            and any(
                dependency not in task.done_dependency_ids and dependency in unresolved
                for dependency in task.depends_on
            )
        }
        if not newly_blocked:
            break
        unresolved.update(newly_blocked)

    for task_id in sorted(unresolved - gate_blocked, key=lambda value: value.int):
        _block_on_dependencies(st, eligible[task_id], tasks)
    candidates = {task_id: task for task_id, task in eligible.items() if task_id not in unresolved}

    dependents: dict[UUID, list[UUID]] = {task_id: [] for task_id in candidates}
    indegree = {task_id: 0 for task_id in candidates}
    for task_id, task in candidates.items():
        for dependency in task.depends_on:
            if dependency in task.done_dependency_ids or dependency not in candidates:
                continue
            dependents[dependency].append(task_id)
            indegree[task_id] += 1

    ready = [(_sort_key(task), task.id) for task in candidates.values() if indegree[task.id] == 0]
    heapq.heapify(ready)
    ordered: list[TaskIn] = []
    while ready:
        _, task_id = heapq.heappop(ready)
        ordered.append(candidates[task_id])
        for dependent in dependents[task_id]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                heapq.heappush(ready, (_sort_key(candidates[dependent]), dependent))

    cyclic_or_downstream = set(candidates) - {task.id for task in ordered}
    for task_id in sorted(cyclic_or_downstream, key=lambda value: value.int):
        _block_on_dependencies(st, candidates[task_id], tasks)
    return ordered
