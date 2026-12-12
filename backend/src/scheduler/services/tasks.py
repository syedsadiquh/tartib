"""Task creation, reading and the capture gates (BE-07).

Validation that the database cannot express lives here: vocabulary keys, the slot
grid, subtask weights, dependency existence and calendar inference. Nothing falls
back to a guess — a task without a calendar keeps ``calendar_id = None`` and the
``missing_calendar`` gate, which is what SET-3 asks for.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.constants import TASK_DONE_RETENTION_DAYS
from scheduler.models import (
    OWNER_ID,
    Calendar,
    Placement,
    Subtask,
    Task,
    TaskDependency,
)
from scheduler.schemas.common import DepOut, FlagOut, PlacementBrief, SubtaskOut
from scheduler.schemas.tasks import TaskCounts, TaskIn, TaskOut
from scheduler.services import activity, jobs
from scheduler.services.actor import ActorContext, stamp
from scheduler.services.settings import AppSettings, get_settings

TERMINAL_STATES = ("done", "skipped")
AGENT_PREFIX = "agent:"


class TaskValidationError(ValueError):
    """A request reached the service but violates a task rule."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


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


def _sync_subtasks(session: Session, task: Task, payload: TaskIn) -> None:
    """Create the submitted subtasks and make weights agree with the estimate."""
    kept = [item for item in payload.subtasks if not item.dropped]
    total = sum(item.weight_min for item in kept)
    if payload.est_min is None:
        if total == 0:
            return
        task.est_min = total
    elif total and total != task.est_min:
        raise TaskValidationError(
            "SUBTASK_WEIGHTS_MISMATCH",
            "Subtask weights must add up to est_min.",
            {"est_min": task.est_min, "sum": total},
        )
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
