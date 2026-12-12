"""Task creation, reading and the capture gates (BE-07).

Validation that the database cannot express lives here: vocabulary keys, the slot
grid, subtask weights, dependency existence and calendar inference. Nothing falls
back to a guess — a task without a calendar keeps ``calendar_id = None`` and the
``missing_calendar`` gate, which is what SET-3 asks for.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, or_, select
from sqlalchemy import update as sql_update
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.constants import TASK_DONE_RETENTION_DAYS
from scheduler.models import (
    OWNER_ID,
    Calendar,
    Job,
    Placement,
    Subtask,
    Task,
    TaskDependency,
)
from scheduler.schemas.common import DepOut, FlagOut, PlacementBrief, SubtaskOut
from scheduler.schemas.tasks import (
    DeferIn,
    ProgressIn,
    SubtaskIn,
    TaskCounts,
    TaskIn,
    TaskOut,
    TaskPatch,
)
from scheduler.schemas.undo import UndoOut
from scheduler.services import activity, jobs, undo
from scheduler.services.actor import ActorContext, stamp
from scheduler.services.settings import AppSettings, get_settings

TERMINAL_STATES = ("done", "skipped")
AGENT_PREFIX = "agent:"
# TSK-3: PATCH only moves between the two pre-planning buckets. Everything else is the
# planner's call (inbox→scheduled) or a dedicated action endpoint (BE-09).
PATCHABLE_TRANSITIONS: dict[str, set[str]] = {
    "inbox": {"backlog"},
    "backlog": {"inbox"},
}


class TaskValidationError(ValueError):
    """A request reached the service but violates a task rule."""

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


def _vocab_keys(settings: AppSettings, kind: str) -> set[str]:
    return {entry.key for entry in settings.vocabulary if entry.kind == kind and entry.enabled}


def _check_vocab(settings: AppSettings, kind: str, key: str | None, field: str) -> None:
    if key is None:
        return
    if key not in _vocab_keys(settings, kind):
        raise TaskValidationError(
            "UNKNOWN_VOCAB",
            f"{field} '{key}' is not an enabled {kind} option.",
            {"field": field, "kind": kind, "key": key},
        )


def _subject_meta(settings: AppSettings, key: str | None) -> dict[str, Any]:
    if key is None:
        return {}
    for entry in settings.vocabulary:
        if entry.kind == "subject" and entry.key == key:
            return entry.meta
    return {}


def _infer_calendar(
    session: Session, settings: AppSettings, subject_key: str | None
) -> UUID | None:
    """Use the subject's configured default calendar, never another calendar (SET-3)."""
    raw = _subject_meta(settings, subject_key).get("default_calendar_id")
    if raw is None:
        return None
    try:
        calendar_id = UUID(str(raw))
    except ValueError:
        return None
    exists = session.scalar(
        select(Calendar.id).where(Calendar.id == calendar_id, Calendar.user_id == OWNER_ID)
    )
    return calendar_id if exists is not None else None


def _check_grid(settings: AppSettings, est_min: int | None) -> None:
    granularity = settings.block_rules.slot_granularity_min
    if est_min is None or granularity <= 1 or est_min % granularity == 0:
        return
    nearest = round(est_min / granularity) * granularity
    raise TaskValidationError(
        "NOT_ON_GRID",
        f"est_min must be a multiple of {granularity} minutes.",
        {
            "est_min": est_min,
            "granularity": granularity,
            "nearest": [nearest, nearest + granularity],
        },
    )


def _reconcile_estimate(task: Task, items: list[SubtaskIn], est_min: int | None) -> None:
    """Make the estimate and the non-dropped subtask weights agree (BE-07 rule 3)."""
    total = sum(item.weight_min for item in items if not item.dropped)
    if est_min is None:
        if items and total:
            task.est_min = total
        return
    task.est_min = est_min
    if items and total != est_min:
        raise TaskValidationError(
            "SUBTASK_WEIGHTS_MISMATCH",
            "Subtask weights must add up to est_min.",
            {"est_min": est_min, "sum": total},
        )


def _sync_subtasks(session: Session, task: Task, payload: TaskIn) -> None:
    """Create the submitted subtasks for a brand-new task."""
    _reconcile_estimate(task, payload.subtasks, payload.est_min)
    for position, item in enumerate(payload.subtasks):
        session.add(
            Subtask(
                task_id=task.id,
                name=item.name,
                weight_min=item.weight_min,
                sort=position,
                done=item.done,
                dropped=item.dropped,
            )
        )


def _replace_subtasks(session: Session, task: Task, items: list[SubtaskIn]) -> None:
    """Replace semantics: keep rows whose id is sent, drop the rest, add the new ones."""
    existing = {
        row.id: row
        for row in session.scalars(select(Subtask).where(Subtask.task_id == task.id)).all()
    }
    sent = [item.id for item in items if item.id is not None]
    unknown = [str(subtask_id) for subtask_id in sent if subtask_id not in existing]
    if unknown:
        raise TaskValidationError(
            "UNKNOWN_SUBTASK",
            "Some subtasks do not belong to this task.",
            {"missing": unknown},
        )
    for subtask_id, row in existing.items():
        if subtask_id not in sent:
            session.delete(row)
    for position, item in enumerate(items):
        row = existing.get(item.id) if item.id is not None else None
        if row is None:
            session.add(
                Subtask(
                    task_id=task.id,
                    name=item.name,
                    weight_min=item.weight_min,
                    sort=position,
                    done=item.done,
                    dropped=item.dropped,
                )
            )
            continue
        row.name = item.name
        row.weight_min = item.weight_min
        row.sort = position
        row.done = item.done
        row.dropped = item.dropped
    session.flush()


def _check_no_cycle(session: Session, task_id: UUID, depends_on: list[UUID]) -> None:
    """Reject a dependency graph where `task_id` can reach itself (BE-07 rule 4)."""
    graph: dict[UUID, set[UUID]] = {}
    for owner, dependency in session.execute(
        select(TaskDependency.task_id, TaskDependency.depends_on_task_id)
    ).all():
        graph.setdefault(owner, set()).add(dependency)
    graph[task_id] = set(depends_on)

    stack = list(depends_on)
    seen: set[UUID] = set()
    while stack:
        current = stack.pop()
        if current == task_id:
            raise TaskValidationError(
                "DEPENDENCY_CYCLE",
                "A task cannot depend on itself, directly or through another task.",
                {"task_id": str(task_id), "via": str(current)},
            )
        if current in seen:
            continue
        seen.add(current)
        stack.extend(graph.get(current, ()))


def _check_dependencies(session: Session, depends_on: list[UUID]) -> None:
    if not depends_on:
        return
    found = set(
        session.scalars(
            select(Task.id).where(
                Task.id.in_(depends_on), Task.user_id == OWNER_ID, Task.archived_at.is_(None)
            )
        ).all()
    )
    missing = [str(task_id) for task_id in depends_on if task_id not in found]
    if missing:
        raise TaskValidationError(
            "UNKNOWN_DEPENDENCY", "Some dependencies do not exist.", {"missing": missing}
        )


def _add_dependencies(session: Session, task: Task, depends_on: list[UUID]) -> None:
    for dependency_id in depends_on:
        session.add(TaskDependency(task_id=task.id, depends_on_task_id=dependency_id))


def _gate_names(session: Session, task: Task, settings: AppSettings) -> list[str]:
    gates: list[str] = []
    if task.est_min is None:
        gates.append("missing_estimate")
    if task.priority_key is None:
        gates.append("missing_priority")
    if task.calendar_id is None:
        gates.append("missing_calendar")
    if task.deferred_until is not None:
        zone = ZoneInfo(settings.general.timezone)
        if task.deferred_until >= now().astimezone(zone).date():
            gates.append("deferred")
    dependencies = session.scalars(
        select(Task.state)
        .join(TaskDependency, TaskDependency.depends_on_task_id == Task.id)
        .where(TaskDependency.task_id == task.id)
    ).all()
    if any(state not in TERMINAL_STATES for state in dependencies):
        gates.append("dependency_incomplete")
    return gates


def _placement_briefs(session: Session, task: Task) -> list[PlacementBrief]:
    rows = session.execute(
        select(Placement, Calendar.color)
        .join(Calendar, Calendar.id == Placement.calendar_id)
        .where(
            Placement.ref_type == "task",
            Placement.ref_id == task.id,
            Placement.status == "active",
        )
        .order_by(Placement.start_at)
    ).all()
    briefs: list[PlacementBrief] = []
    for placement, color in rows:
        meta = placement.meta or {}
        briefs.append(
            PlacementBrief(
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
        )
    return briefs


def task_out(session: Session, task: Task, settings: AppSettings) -> TaskOut:
    """Assemble the API view of one task."""
    subtasks = session.scalars(
        select(Subtask).where(Subtask.task_id == task.id).order_by(Subtask.sort)
    ).all()
    dependencies = session.execute(
        select(Task, func.count(Placement.id))
        .join(TaskDependency, TaskDependency.depends_on_task_id == Task.id)
        .outerjoin(
            Placement,
            (Placement.ref_id == Task.id)
            & (Placement.ref_type == "task")
            & (Placement.status == "active"),
        )
        .where(TaskDependency.task_id == task.id)
        .group_by(Task.id)
    ).all()
    placements = _placement_briefs(session, task)
    flag = (
        FlagOut(
            code=task.flag_code,
            detail=task.flag_reason or "",
            short_min=task.flag_short_min,
            raised_at=task.flag_raised_at,
        )
        if task.flag_code
        else None
    )
    return TaskOut(
        id=task.id,
        title=task.title,
        notes=task.notes,
        est_min=task.est_min,
        priority_key=task.priority_key,
        deadline=task.deadline,
        effort_key=task.effort_key,
        split_key=task.split_key,
        subject_key=task.subject_key,
        calendar_id=task.calendar_id,
        calendar_inferred=task.calendar_inferred,
        min_chunk_min=task.min_chunk_min,
        state=task.state,
        logged_min=task.logged_min,
        remaining_min=None if task.est_min is None else max(task.est_min - task.logged_min, 0),
        completed_at=task.completed_at,
        deferred_until=task.deferred_until,
        flag=flag,
        gates=_gate_names(session, task, settings),
        subtasks=[
            SubtaskOut(
                id=item.id,
                name=item.name,
                weight_min=item.weight_min,
                sort=item.sort,
                done=item.done,
                dropped=item.dropped,
            )
            for item in subtasks
        ],
        depends_on=[
            DepOut(
                id=dependency.id,
                title=dependency.title,
                state=dependency.state,
                fully_placed=placed_count >= (dependency.est_min or 0)
                and dependency.est_min is not None,
            )
            for dependency, placed_count in dependencies
        ],
        placements=placements,
        next_block=placements[0] if placements else None,
        created_by=task.created_by,
        created_auto_approved=task.created_auto_approved,
        updated_by=task.updated_by,
        updated_auto_approved=task.updated_auto_approved,
        is_ai=task.created_by.startswith(AGENT_PREFIX) or task.updated_by.startswith(AGENT_PREFIX),
        is_auto=task.created_auto_approved or task.updated_auto_approved,
        source=task.source,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def create(actor: ActorContext, session: Session, payload: TaskIn) -> TaskOut:
    """Validate and insert one task, its subtasks and its dependencies."""
    settings = get_settings(session)
    _check_vocab(settings, "priority", payload.priority_key, "priority_key")
    _check_vocab(settings, "effort", payload.effort_key, "effort_key")
    _check_vocab(settings, "split_mode", payload.split_key, "split_key")
    _check_vocab(settings, "subject", payload.subject_key, "subject_key")
    _check_grid(settings, payload.est_min)
    _check_dependencies(session, payload.depends_on)

    calendar_id = payload.calendar_id or _infer_calendar(session, settings, payload.subject_key)
    task = Task(
        user_id=OWNER_ID,
        title=payload.title,
        notes=payload.notes,
        est_min=payload.est_min,
        priority_key=payload.priority_key,
        deadline=payload.deadline,
        effort_key=payload.effort_key or settings.task_defaults.effort_key,
        split_key=payload.split_key or settings.task_defaults.split_key,
        subject_key=payload.subject_key,
        calendar_id=calendar_id,
        calendar_inferred=payload.calendar_id is None and calendar_id is not None,
        min_chunk_min=payload.min_chunk_min or settings.block_rules.min_chunk_min,
        state=payload.state,
        deferred_until=payload.deferred_until,
        recurrence=payload.recurrence.model_dump(mode="json") if payload.recurrence else None,
        source="manual",
    )
    stamp(actor, task, created=True)
    session.add(task)
    session.flush()
    _sync_subtasks(session, task, payload)
    _add_dependencies(session, task, payload.depends_on)
    _check_no_cycle(session, task.id, payload.depends_on)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "created",
        f"Created '{task.title}'",
        {"state": task.state},
    )
    jobs.enqueue_replan(session, "task_change", settings.block_rules.replan_debounce_sec)
    session.flush()
    return task_out(session, task, settings)


def get(session: Session, task_id: UUID) -> TaskOut | None:
    """Return one non-archived task, or None."""
    task = session.scalar(
        select(Task).where(Task.id == task_id, Task.user_id == OWNER_ID, Task.archived_at.is_(None))
    )
    if task is None:
        return None
    return task_out(session, task, get_settings(session))


def _active_tasks(session: Session):
    cutoff = now() - timedelta(days=TASK_DONE_RETENTION_DAYS)
    return select(Task).where(
        Task.user_id == OWNER_ID,
        Task.archived_at.is_(None),
        or_(Task.state != "done", Task.completed_at.is_(None), Task.completed_at >= cutoff),
    )


def counts(session: Session) -> TaskCounts:
    """Tab counters over the default (non-archived) task set."""
    rows = session.execute(
        select(
            Task.state,
            Task.deadline,
            Task.created_by,
            Task.created_auto_approved,
            Task.updated_auto_approved,
        )
        .select_from(Task)
        .where(Task.user_id == OWNER_ID, Task.archived_at.is_(None))
    ).all()
    counts_by_state: dict[str, int] = {}
    overdue = by_agent = auto_approved = 0
    current = now()
    for state, deadline, created_by, created_auto, updated_auto in rows:
        counts_by_state[state] = counts_by_state.get(state, 0) + 1
        if deadline is not None and deadline < current and state not in TERMINAL_STATES:
            overdue += 1
        if str(created_by).startswith(AGENT_PREFIX):
            by_agent += 1
        if created_auto or updated_auto:
            auto_approved += 1
    return TaskCounts(
        all=len(rows),
        inbox=counts_by_state.get("inbox", 0),
        scheduled=counts_by_state.get("scheduled", 0),
        overdue=overdue,
        backlog=counts_by_state.get("backlog", 0),
        done=counts_by_state.get("done", 0),
        by_agent=by_agent,
        auto_approved=auto_approved,
    )


def list_tasks(
    session: Session,
    *,
    states: list[str] | None = None,
    flagged: bool | None = None,
    subject: str | None = None,
    q: str | None = None,
    created_by: str = "any",
    agent_name: str | None = None,
    auto_approved: bool | None = None,
    deadline_before=None,
    sort: str = "deadline",
) -> tuple[list[TaskOut], TaskCounts]:
    """Filter, sort and serialise tasks plus the global tab counters."""
    statement = _active_tasks(session)
    if states:
        statement = statement.where(Task.state.in_(states))
    if flagged is not None:
        statement = statement.where(
            Task.flag_code.is_not(None) if flagged else Task.flag_code.is_(None)
        )
    if subject:
        statement = statement.where(Task.subject_key == subject)
    if q:
        statement = statement.where(Task.title.ilike(f"%{q}%"))
    if created_by == "me":
        statement = statement.where(~Task.created_by.startswith(AGENT_PREFIX))
    elif created_by == "agent":
        statement = statement.where(Task.created_by.startswith(AGENT_PREFIX))
    if agent_name:
        statement = statement.where(Task.created_by == f"{AGENT_PREFIX}{agent_name}")
    if auto_approved is not None:
        condition = or_(Task.created_auto_approved.is_(True), Task.updated_auto_approved.is_(True))
        statement = statement.where(condition if auto_approved else ~condition)
    if deadline_before is not None:
        statement = statement.where(Task.deadline <= deadline_before)

    order = {
        "deadline": (Task.deadline.asc().nullslast(), Task.id),
        "created": (Task.created_at.desc(), Task.id),
        "priority": (Task.priority_key.asc().nullslast(), Task.deadline.asc().nullslast(), Task.id),
    }[sort]
    settings = get_settings(session)
    tasks = session.scalars(statement.order_by(*order)).all()
    return [task_out(session, task, settings) for task in tasks], counts(session)


def _load(session: Session, task_id: UUID) -> Task | None:
    """Load one non-archived task of the owner, or None."""
    return session.scalar(
        select(Task).where(Task.id == task_id, Task.user_id == OWNER_ID, Task.archived_at.is_(None))
    )


def _next(values: dict[str, Any], task: Task, field: str) -> Any:
    """The value a patch would leave behind: the sent one, else the stored one."""
    return values[field] if field in values else getattr(task, field)


def _check_transition(current: str, target: str) -> None:
    """TSK-3: only the two pre-planning moves are patchable."""
    if current == target:
        return
    if target in PATCHABLE_TRANSITIONS.get(current, set()):
        return
    raise TaskValidationError(
        "INVALID_TRANSITION",
        f"A task cannot move from '{current}' to '{target}' here.",
        {"from": current, "to": target},
    )


def update(
    actor: ActorContext, session: Session, task_id: UUID, patch: TaskPatch
) -> TaskOut | None:
    """Apply only the sent fields to one task, re-validating what they affect."""
    task = _load(session, task_id)
    if task is None:
        return None
    settings = get_settings(session)
    values = patch.model_dump(exclude_unset=True)
    changed = sorted(values)

    if "title" in values and values["title"] is not None:
        task.title = values["title"]
    if "notes" in values and values["notes"] is not None:
        task.notes = values["notes"]

    _check_vocab(settings, "priority", _next(values, task, "priority_key"), "priority_key")
    _check_vocab(settings, "effort", _next(values, task, "effort_key"), "effort_key")
    _check_vocab(settings, "split_mode", _next(values, task, "split_key"), "split_key")
    _check_vocab(settings, "subject", _next(values, task, "subject_key"), "subject_key")

    if "est_min" in values:
        _check_grid(settings, values["est_min"])
    if "priority_key" in values:
        task.priority_key = values["priority_key"]
    if "deadline" in values:
        task.deadline = values["deadline"]
    if "effort_key" in values and values["effort_key"] is not None:
        task.effort_key = values["effort_key"]
    if "split_key" in values and values["split_key"] is not None:
        task.split_key = values["split_key"]
    if "min_chunk_min" in values and values["min_chunk_min"] is not None:
        task.min_chunk_min = values["min_chunk_min"]
    if "deferred_until" in values:
        task.deferred_until = values["deferred_until"]
    if "recurrence" in values:
        task.recurrence = (
            patch.recurrence.model_dump(mode="json") if patch.recurrence is not None else None
        )
    if "state" in values and values["state"] is not None:
        _check_transition(task.state, values["state"])
        task.state = values["state"]

    if "calendar_id" in values and patch.calendar_id is not None:
        task.calendar_id = patch.calendar_id
        task.calendar_inferred = False
    if "subject_key" in values:
        task.subject_key = values["subject_key"]
        if patch.calendar_id is None and (task.calendar_id is None or task.calendar_inferred):
            inferred = _infer_calendar(session, settings, task.subject_key)
            task.calendar_id = inferred
            task.calendar_inferred = inferred is not None

    if "subtasks" in values and patch.subtasks is not None:
        est_sent = values.get("est_min")
        kept_total = sum(item.weight_min for item in patch.subtasks if not item.dropped)
        if est_sent is None and any(item.dropped for item in patch.subtasks):
            # Dropping scope shrinks the estimate to what is left (D-62).
            if kept_total:
                task.est_min = kept_total
        else:
            _reconcile_estimate(task, patch.subtasks, est_sent)
            if est_sent is not None:
                task.est_min = est_sent
        _replace_subtasks(session, task, patch.subtasks)
    elif "est_min" in values:
        kept = [
            row.weight_min
            for row in session.scalars(
                select(Subtask).where(Subtask.task_id == task.id, Subtask.dropped.is_(False))
            ).all()
        ]
        if kept and sum(kept) != values["est_min"]:
            raise TaskValidationError(
                "SUBTASK_WEIGHTS_MISMATCH",
                "Subtask weights must add up to est_min.",
                {"est_min": values["est_min"], "sum": sum(kept)},
            )
        task.est_min = values["est_min"]

    if "depends_on" in values and values["depends_on"] is not None:
        _check_dependencies(session, values["depends_on"])
        _check_no_cycle(session, task.id, values["depends_on"])
        session.execute(delete(TaskDependency).where(TaskDependency.task_id == task.id))
        _add_dependencies(session, task, values["depends_on"])

    stamp(actor, task)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "updated",
        f"Updated '{task.title}'",
        {"fields": changed},
    )
    jobs.enqueue_replan(session, "task_change", settings.block_rules.replan_debounce_sec)
    session.flush()
    return task_out(session, task, settings)


def archive(actor: ActorContext, session: Session, task_id: UUID) -> tuple[Task, UndoOut] | None:
    """Soft-delete a task (user only) and hand back its 15-second undo token.

    Placements are not touched here: the archived task drops out of the next planner
    snapshot, so the diff emits `PRECLEAN_SOURCE_CLOSED` deletes through the calendar writer.
    """
    if actor.is_agent:
        raise TaskValidationError(
            "FORBIDDEN_ACTOR",
            "Only the user can delete a task.",
            {"actor": actor.actor},
            status=403,
        )
    task = _load(session, task_id)
    if task is None:
        return None
    settings = get_settings(session)
    task.archived_at = now()
    stamp(actor, task)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "archived",
        f"Archived '{task.title}'",
        {"state": task.state},
    )
    jobs.enqueue_replan(session, "task_change", settings.block_rules.replan_debounce_sec)
    undo_token = undo.register(
        actor,
        session,
        "task.archive",
        {"service": "tasks.unarchive", "args": {"task_id": str(task.id)}},
        f"Deleted '{task.title}'",
    )
    session.flush()
    return task, undo_token


def _undo_unarchive(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    """Undo handler: clear `archived_at` and record the restoration."""
    raw = args.get("task_id")
    try:
        task_id = UUID(str(raw))
    except TypeError, ValueError:
        task = None
    else:
        task = session.scalar(select(Task).where(Task.id == task_id, Task.user_id == OWNER_ID))
    if task is None:
        raise TaskValidationError(
            "TASK_NOT_FOUND", "Task no longer exists.", {"task_id": str(raw)}, status=404
        )
    task.archived_at = None
    stamp(actor, task)
    activity.record(actor, session, "task", task.id, "restored", f"Restored '{task.title}'", {})
    session.flush()


undo.register_handler("tasks.unarchive", _undo_unarchive)


def _subtask(session: Session, task: Task, subtask_id: UUID) -> Subtask:
    """Load one subtask of this task or explain why it is not toggleable."""
    row = session.scalar(
        select(Subtask).where(Subtask.id == subtask_id, Subtask.task_id == task.id)
    )
    if row is None:
        raise TaskValidationError(
            "SUBTASK_NOT_FOUND",
            f"Subtask {subtask_id} does not belong to this task.",
            {"subtask_id": str(subtask_id)},
            status=404,
        )
    if row.dropped:
        raise TaskValidationError(
            "SUBTASK_DROPPED",
            "A dropped subtask cannot be ticked.",
            {"subtask_id": str(subtask_id)},
        )
    return row


def _apply_logged(task: Task, delta: int) -> None:
    """Move logged minutes by `delta`, never below zero or above the estimate (TSK-8)."""
    logged = task.logged_min + delta
    ceiling = task.est_min if task.est_min is not None else logged
    task.logged_min = max(0, min(logged, ceiling))


def toggle_subtask(
    actor: ActorContext, session: Session, task_id: UUID, subtask_id: UUID
) -> tuple[TaskOut, UndoOut] | None:
    """Flip one subtask and move the logged minutes by its weight (BE-08, TSK-8)."""
    task = _load(session, task_id)
    if task is None:
        return None
    settings = get_settings(session)
    row = _subtask(session, task, subtask_id)
    previous_done = row.done
    previous_logged = task.logged_min
    row.done = not previous_done
    _apply_logged(task, row.weight_min if row.done else -row.weight_min)
    stamp(actor, task)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "subtask_toggled",
        f"{'Ticked' if row.done else 'Unticked'} '{row.name}' on '{task.title}'",
        {"subtask_id": str(row.id), "done": row.done, "logged_min": task.logged_min},
    )
    jobs.enqueue_replan(session, "task_change", settings.block_rules.replan_debounce_sec)
    token = undo.register(
        actor,
        session,
        "task.subtask_toggle",
        {
            "service": "tasks.untoggle_subtask",
            "args": {
                "task_id": str(task.id),
                "subtask_id": str(row.id),
                "done": previous_done,
                "logged_min": previous_logged,
            },
        },
        f"{'Ticked' if row.done else 'Unticked'} '{row.name}'",
    )
    session.flush()
    return task_out(session, task, settings), token


def _undo_subtask_toggle(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    """Undo handler: restore the subtask flag and the logged minutes it moved."""
    task = session.scalar(
        select(Task).where(Task.id == UUID(str(args.get("task_id"))), Task.user_id == OWNER_ID)
    )
    if task is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The toggled task no longer exists.", 409)
    try:
        row = _subtask(session, task, UUID(str(args.get("subtask_id"))))
    except TaskValidationError as exc:
        raise undo.UndoError("UNDO_UNAVAILABLE", exc.message, 409) from exc
    row.done = bool(args.get("done"))
    task.logged_min = int(args.get("logged_min", task.logged_min))
    stamp(actor, task)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "subtask_untoggled",
        f"Reverted '{row.name}' on '{task.title}'",
        {"subtask_id": str(row.id), "done": row.done},
    )
    session.flush()


undo.register_handler("tasks.untoggle_subtask", _undo_subtask_toggle)


# TSK-3 transition table (rule 6). `inbox→scheduled` and `scheduled→inbox` are listed for
# completeness but only the planner performs them; the action endpoint below exposes the rest.
TASK_TRANSITIONS: dict[str, set[str]] = {
    "inbox": {"scheduled", "backlog", "done", "skipped"},
    "scheduled": {"in_progress", "partial", "done", "skipped", "inbox", "backlog"},
    "in_progress": {"partial", "done", "skipped", "scheduled"},
    "partial": {"in_progress", "done", "skipped", "scheduled"},
    "backlog": {"inbox"},
    "done": {"scheduled"},
    "skipped": {"inbox"},
}
ACTION_STATES = {"done", "skipped", "backlog", "inbox"}
TERMINAL_STATES = ("done", "skipped")


def _running_block(session: Session, task: Task) -> bool:
    """Whether an active block of this task covers the current instant."""
    current = now()
    found = session.scalar(
        select(Placement.id).where(
            Placement.ref_type == "task",
            Placement.ref_id == task.id,
            Placement.status == "active",
            Placement.start_at <= current,
            Placement.end_at > current,
        )
    )
    return found is not None


def _snapshot(task: Task, subtask_rows: list[tuple[UUID, bool]]) -> dict[str, Any]:
    """State an inverse handler needs to put progress back exactly as it was."""
    return {
        "logged_min": task.logged_min,
        "state": task.state,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        "subtasks": [{"id": str(row_id), "done": done} for row_id, done in subtask_rows],
    }


def _finish(task: Task) -> None:
    """Mark a task done: its remaining minutes are spent and it carries a completion time."""
    if task.est_min is not None:
        task.logged_min = task.est_min
    task.state = "done"
    task.completed_at = now()


def _settle_progress(session: Session, task: Task) -> None:
    """Pick in_progress, partial or done after minutes land (TSK-4)."""
    if task.est_min is not None and task.logged_min >= task.est_min:
        _finish(task)
        return
    if _running_block(session, task) and task.state != "in_progress":
        if task.state in ("backlog", "inbox", "scheduled", "partial"):
            task.state = "in_progress"
        return
    if task.logged_min > 0 and task.state in ("inbox", "backlog", "scheduled"):
        task.state = "partial"


def progress(
    actor: ActorContext, session: Session, task_id: UUID, payload: ProgressIn
) -> tuple[TaskOut, UndoOut] | None:
    """Record minutes, a completion or ticked subtasks — and settle the state (TSK-4)."""
    task = _load(session, task_id)
    if task is None:
        return None
    settings = get_settings(session)
    rows = [_subtask(session, task, subtask_id) for subtask_id in (payload.subtask_ids or [])]
    before = _snapshot(task, [(row.id, row.done) for row in rows])

    if payload.minutes is not None:
        _apply_logged(task, payload.minutes)
    elif payload.done:
        _finish(task)
    else:
        for row in rows:
            if not row.done:
                row.done = True
                _apply_logged(task, row.weight_min)

    if payload.done is not True:
        _settle_progress(session, task)
    stamp(actor, task)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "progress",
        f"Logged progress on '{task.title}'",
        {
            "minutes": payload.minutes,
            "done": payload.done,
            "subtask_ids": [str(item) for item in payload.subtask_ids or []],
            "logged_min": task.logged_min,
            "state": task.state,
        },
    )
    jobs.enqueue_replan(session, "task_change", settings.block_rules.replan_debounce_sec)
    token = undo.register(
        actor,
        session,
        "task.progress",
        {"service": "tasks.unprogress", "args": {"task_id": str(task.id), **before}},
        "Logged progress",
    )
    session.flush()
    return task_out(session, task, settings), token


def _undo_progress(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    """Undo handler: restore logged minutes, state, completion time and ticked subtasks."""
    task = session.scalar(
        select(Task).where(Task.id == UUID(str(args.get("task_id"))), Task.user_id == OWNER_ID)
    )
    if task is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The progressed task no longer exists.", 409)
    task.logged_min = int(args.get("logged_min", task.logged_min))
    task.state = str(args.get("state", task.state))
    raw_completed = args.get("completed_at")
    task.completed_at = datetime.fromisoformat(raw_completed) if raw_completed else None
    for item in args.get("subtasks", []) or []:
        row = session.scalar(
            select(Subtask).where(Subtask.task_id == task.id, Subtask.id == UUID(str(item["id"])))
        )
        if row is not None:
            row.done = bool(item["done"])
    stamp(actor, task)
    activity.record(actor, session, "task", task.id, "progress_undone", "Reverted progress", {})
    session.flush()


undo.register_handler("tasks.unprogress", _undo_progress)


def defer(
    actor: ActorContext, session: Session, task_id: UUID, payload: DeferIn
) -> tuple[TaskOut, UndoOut] | None:
    """Defer a task to `until`, optionally shifting the deadline by the same days (BE-09)."""
    task = _load(session, task_id)
    if task is None:
        return None
    settings = get_settings(session)
    zone = ZoneInfo(settings.general.timezone)
    previous_until = task.deferred_until
    previous_deadline = task.deadline
    today = now().astimezone(zone).date()
    if payload.until < today:
        raise TaskValidationError(
            "DEFER_IN_PAST",
            "A task cannot be deferred to a date in the past.",
            {"until": payload.until.isoformat(), "today": today.isoformat()},
        )
    task.deferred_until = payload.until
    if payload.move_deadline and task.deadline is not None:
        task.deadline = task.deadline + timedelta(days=(payload.until - today).days)
    stamp(actor, task)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "deferred",
        f"Deferred '{task.title}' until {payload.until.isoformat()}",
        {"until": payload.until.isoformat(), "move_deadline": payload.move_deadline},
    )
    debounce = 0 if payload.replan_now else settings.block_rules.replan_debounce_sec
    jobs.enqueue_replan(session, "task.deferred", debounce)
    if payload.replan_now:
        # The queue keeps the later of two run times, so push the coalesced job to now (D-63).
        session.execute(
            sql_update(Job)
            .where(Job.dedupe_key == "replan", Job.status == "queued")
            .values(run_after=now())
        )
    token = undo.register(
        actor,
        session,
        "task.defer",
        {
            "service": "tasks.undefer",
            "args": {
                "task_id": str(task.id),
                "deferred_until": previous_until.isoformat() if previous_until else None,
                "deadline": previous_deadline.isoformat() if previous_deadline else None,
            },
        },
        f"Deferred until {payload.until.isoformat()}",
    )
    session.flush()
    return task_out(session, task, settings), token


def _undo_defer(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    """Undo handler: put the deferral and the deadline back."""
    task = session.scalar(
        select(Task).where(Task.id == UUID(str(args.get("task_id"))), Task.user_id == OWNER_ID)
    )
    if task is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The deferred task no longer exists.", 409)
    raw_until = args.get("deferred_until")
    task.deferred_until = date.fromisoformat(raw_until) if raw_until else None
    raw_deadline = args.get("deadline")
    task.deadline = datetime.fromisoformat(raw_deadline) if raw_deadline else None
    stamp(actor, task)
    activity.record(actor, session, "task", task.id, "defer_undone", "Reverted deferral", {})
    session.flush()


undo.register_handler("tasks.undefer", _undo_defer)


def set_state(
    actor: ActorContext, session: Session, task_id: UUID, target: str
) -> tuple[TaskOut, UndoOut] | None:
    """Apply one user-driven state change through the TSK-3 transition table."""
    task = _load(session, task_id)
    if task is None:
        return None
    if target not in ACTION_STATES:
        raise TaskValidationError(
            "INVALID_TRANSITION",
            f"'{target}' is not a state this endpoint can set.",
            {"state": target},
        )
    if target != task.state and target not in TASK_TRANSITIONS.get(task.state, set()):
        raise TaskValidationError(
            "INVALID_TRANSITION",
            f"A task cannot move from '{task.state}' to '{target}'.",
            {"from": task.state, "to": target},
        )
    settings = get_settings(session)
    previous_state = task.state
    previous_completed = task.completed_at
    previous_logged = task.logged_min
    if target == "done":
        _finish(task)
    else:
        task.state = target
        if target not in TERMINAL_STATES:
            task.completed_at = None
    stamp(actor, task)
    activity.record(
        actor,
        session,
        "task",
        task.id,
        "state_changed",
        f"Moved '{task.title}' to {target}",
        {"from": previous_state, "to": target},
    )
    jobs.enqueue_replan(session, "task_change", settings.block_rules.replan_debounce_sec)
    token = undo.register(
        actor,
        session,
        "task.state",
        {
            "service": "tasks.set_state",
            "args": {
                "task_id": str(task.id),
                "state": previous_state,
                "completed_at": previous_completed.isoformat() if previous_completed else None,
                "logged_min": previous_logged,
            },
        },
        f"Moved to {target}",
    )
    session.flush()
    return task_out(session, task, settings), token


def _undo_state(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    """Undo handler: restore the previous state, completion time and logged minutes."""
    task = session.scalar(
        select(Task).where(Task.id == UUID(str(args.get("task_id"))), Task.user_id == OWNER_ID)
    )
    if task is None:
        raise undo.UndoError("UNDO_UNAVAILABLE", "The task no longer exists.", 409)
    task.state = str(args.get("state", task.state))
    task.logged_min = int(args.get("logged_min", task.logged_min))
    raw_completed = args.get("completed_at")
    task.completed_at = datetime.fromisoformat(raw_completed) if raw_completed else None
    stamp(actor, task)
    activity.record(
        actor, session, "task", task.id, "state_undone", "Reverted the state change", {}
    )
    session.flush()


undo.register_handler("tasks.set_state", _undo_state)
