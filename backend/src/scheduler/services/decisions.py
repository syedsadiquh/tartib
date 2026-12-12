"""Overload decision summaries and counterfactual lever previews (BE-16)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.engine import DayOverride as EngineDayOverride
from scheduler.engine import Flag, OccurrenceIn, PlanInput, PlanOutput, plan, what_if
from scheduler.models import (
    OWNER_ID,
    AgentProposal,
    ImportBatch,
    Subtask,
    Task,
)
from scheduler.schemas.decisions import (
    DecisionFlagOut,
    DecisionsOut,
    LeverCandidateOut,
    TaskLeversOut,
)
from scheduler.schemas.habits import HabitSkipIn
from scheduler.schemas.tasks import SubtaskIn, TaskPatch
from scheduler.services import activity, day_overrides, habits, jobs, snapshot, tasks, undo
from scheduler.services.actor import ActorContext, stamp
from scheduler.services.settings import get_settings


class DecisionError(ValueError):
    """An expected decision or lever request failure."""

    def __init__(self, code: str, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _fixed_input(changed: PlanInput) -> Callable[[PlanInput], PlanInput]:
    def transform(_base: PlanInput) -> PlanInput:
        return changed

    return transform


def _restore_task(actor: ActorContext, session: Session, args: dict[str, Any]) -> None:
    task_id = UUID(str(args["task_id"]))
    task = session.scalar(select(Task).where(Task.id == task_id, Task.user_id == OWNER_ID))
    if task is None:
        raise DecisionError("TASK_NOT_FOUND", "Task no longer exists.", 404)
    raw_deadline = args.get("deadline")
    task.deadline = datetime.fromisoformat(str(raw_deadline)) if raw_deadline else None
    if args.get("est_min") is not None:
        task.est_min = int(args["est_min"])
    dropped = {UUID(str(item["id"])): bool(item["dropped"]) for item in args.get("subtasks", [])}
    if dropped:
        for row in session.scalars(select(Subtask).where(Subtask.task_id == task.id)).all():
            if row.id in dropped:
                row.dropped = dropped[row.id]
    stamp(actor, task)
    activity.record(
        actor, session, "task", task.id, "decision_undone", f"Undid decision for '{task.title}'", {}
    )
    settings = get_settings(session)
    jobs.enqueue_replan(session, "task_change", settings.block_rules.replan_debounce_sec)


undo.register_handler("decisions.restore_task", _restore_task)


def _group(flag: Any) -> Literal["overload", "needs_fields", "blocked", "prayer"]:
    if flag.subject_type == "prayer":
        return "prayer"
    if flag.short_min is not None and flag.short_min > 0:
        return "overload"
    if flag.code.value in {"TASK_BLOCKED_MISSING_FIELDS", "TASK_BLOCKED_NO_CALENDAR"}:
        return "needs_fields"
    return "blocked"


def _flag_out(flag: Any) -> DecisionFlagOut:
    return DecisionFlagOut(
        group=_group(flag),
        code=flag.code.value,
        subject_type=flag.subject_type,
        subject_id=flag.subject_id,
        title=flag.title,
        detail=flag.detail,
        needed_min=flag.needed_min,
        placed_min=flag.placed_min,
        short_min=flag.short_min,
        deadline=flag.deadline,
        levers=list(flag.levers),
        blocked_by=list(flag.blocked_by),
    )


def list_decisions(session: Session) -> DecisionsOut:
    plan_input, _current = snapshot.build(session, now())
    output = plan(plan_input)
    flags = [_flag_out(flag) for flag in output.flags]
    pending_imports = (
        session.scalar(
            select(func.count(ImportBatch.id)).where(
                ImportBatch.user_id == OWNER_ID, ImportBatch.status == "draft"
            )
        )
        or 0
    )
    pending_agents = (
        session.scalar(
            select(func.count(AgentProposal.id)).where(
                AgentProposal.user_id == OWNER_ID, AgentProposal.status == "pending"
            )
        )
        or 0
    )
    counts = {key: 0 for key in ("overload", "needs_fields", "blocked", "prayer")}
    for flag in flags:
        counts[flag.group] += 1
    return DecisionsOut(
        flags=flags,
        import_batches_pending=pending_imports,
        agent_proposals_pending=pending_agents,
        counts=counts,
    )


def _flag_for_task(
    session: Session, task_id: UUID, plan_input: PlanInput
) -> tuple[Task, PlanOutput, Flag | None]:
    task = session.scalar(
        select(Task).where(
            Task.user_id == OWNER_ID,
            Task.id == task_id,
            Task.archived_at.is_(None),
        )
    )
    if task is None:
        raise DecisionError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    output = plan(plan_input)
    flag = next(
        (
            item
            for item in output.flags
            if item.subject_type == "task" and item.subject_id == task_id
        ),
        None,
    )
    return task, output, flag


def _push_deadline_candidate(task: Task, flag: Any, base: PlanInput) -> LeverCandidateOut | None:
    if task.deadline is None or "push_deadline" not in flag.levers:
        return None
    new_deadline = task.deadline + timedelta(days=7)
    changed = replace(
        base,
        tasks=tuple(
            replace(item, deadline=new_deadline) if item.id == task.id else item
            for item in base.tasks
        ),
    )
    after = plan(changed)
    cleared = not any(
        item.subject_type == "task" and item.subject_id == task.id for item in after.flags
    )
    return LeverCandidateOut(
        lever="push_deadline",
        label=(
            f"Push the deadline → {new_deadline.astimezone(base.settings.tz).strftime('%a %d %b')}"
        ),
        params={"new_deadline": new_deadline.isoformat()},
        effect_text="Clears this flag" if cleared else "Moves the deadline by seven days",
        clears_flag=cleared,
        cost_text="Deadline moves 7 days",
    )


def _skip_candidates(task: Task, flag: Any, base: PlanInput) -> list[LeverCandidateOut]:
    if "skip_habit" not in flag.levers:
        return []
    candidates: list[tuple[datetime, int, UUID, str, Any]] = []
    for habit in base.habits:
        if habit.state != "active":
            continue
        eligible = [
            (day, occurrence)
            for day, occurrence in sorted(habit.occurrences.items())
            if day >= base.now.astimezone(base.settings.tz).date()
            and day >= habit.active_from
            and day.isoweekday() in habit.weekdays
            and occurrence.state not in {"done", "skipped", "missed"}
        ]
        for day, _occurrence in eligible:
            changed_occurrences = dict(habit.occurrences)
            skipped_count = 0
            for skipped_day, occurrence in eligible:
                if skipped_day > day:
                    break
                changed_occurrences[skipped_day] = OccurrenceIn(
                    date=skipped_day,
                    state="skipped",
                    occurrence_id=occurrence.occurrence_id,
                )
                skipped_count += 1
            changed_habit = replace(
                habit,
                occurrences=changed_occurrences,
            )
            changed = replace(
                base,
                habits=tuple(
                    changed_habit if item.id == habit.id else item for item in base.habits
                ),
            )
            result = what_if(base, plan(base), _fixed_input(changed))
            if any(item.subject_id == task.id for item in result.flags_cleared):
                candidates.append(
                    (
                        datetime.combine(day, time.min, tzinfo=base.settings.tz),
                        skipped_count,
                        habit.id,
                        habit.name,
                        result,
                    )
                )
    candidates.sort(key=lambda item: (item[1], item[0], item[2].int))
    return [
        LeverCandidateOut(
            lever="skip_habit",
            label=f"Skip {name} {day.strftime('%a %d')}",
            params={"habit_id": str(habit_id), "until": day.date().isoformat()},
            effect_text=result.summary,
            clears_flag=True,
            cost_text=f"Skip {cost} habit occurrence(s)",
        )
        for day, cost, habit_id, name, result in candidates[:3]
    ]


def _make_time_candidate(
    session: Session, task: Task, flag: Any, base: PlanInput
) -> LeverCandidateOut | None:
    if "make_time" not in flag.levers or not flag.short_min:
        return None
    settings = get_settings(session)
    tz = ZoneInfo(settings.general.timezone)
    target_day = (
        flag.deadline.astimezone(tz).date() if flag.deadline else base.now.astimezone(tz).date()
    )
    step = base.settings.slot_granularity_min
    added = ((flag.short_min + step - 1) // step) * step
    existing = {item.date: item for item in base.day_overrides}
    day_hours = base.settings.day_rules.get(target_day.isoweekday())
    current_end = (
        existing[target_day].latest_block_end
        if target_day in existing and existing[target_day].latest_block_end is not None
        else day_hours.latest_block_end
        if day_hours
        else None
    )
    if current_end is None:
        return None
    end_at = datetime.combine(target_day, current_end, tzinfo=tz) + timedelta(minutes=added)
    if end_at.date() != target_day:
        return None
    new_end = end_at.timetz().replace(tzinfo=None)
    override = next((item for item in base.day_overrides if item.date == target_day), None)
    changed_override = (
        replace(
            override,
            latest_block_end=new_end,
        )
        if override
        else EngineDayOverride(
            date=target_day,
            earliest_block=day_hours.earliest_block if day_hours else None,
            latest_block_end=new_end,
        )
    )
    changed = replace(
        base,
        day_overrides=tuple(
            changed_override if item.date == target_day else item for item in base.day_overrides
        )
        if override
        else (*base.day_overrides, changed_override),
    )
    cleared = not any(
        item.subject_type == "task" and item.subject_id == task.id for item in plan(changed).flags
    )
    return LeverCandidateOut(
        lever="make_time",
        label=f"Extend {target_day.strftime('%a')} by {added}m",
        params={"date": target_day.isoformat(), "latest_block_end": new_end.isoformat()},
        effect_text="Clears this flag" if cleared else f"Adds {added}m at the end of the day",
        clears_flag=cleared,
        cost_text=f"Extend the day by {added} minutes",
    )


def _reduce_candidates(
    session: Session, task: Task, flag: Any, base: PlanInput
) -> list[LeverCandidateOut]:
    if "reduce_task" not in flag.levers:
        return []
    rows = session.scalars(
        select(Subtask)
        .where(Subtask.task_id == task.id, Subtask.done.is_(False), Subtask.dropped.is_(False))
        .order_by(Subtask.weight_min, Subtask.sort, Subtask.id)
    ).all()
    task_input = next((item for item in base.tasks if item.id == task.id), None)
    if task_input is None or task_input.remaining_min is None:
        return []
    results: list[tuple[int, int, UUID, Subtask, Any]] = []
    for row in rows:
        unit_minutes = list(task_input.unit_minutes)
        if row.weight_min in unit_minutes:
            unit_minutes.remove(row.weight_min)
        changed_task = replace(
            task_input,
            remaining_min=max(0, task_input.remaining_min - row.weight_min),
            unit_minutes=tuple(unit_minutes),
        )
        changed = replace(
            base,
            tasks=tuple(changed_task if item.id == task.id else item for item in base.tasks),
        )
        result = what_if(base, plan(base), _fixed_input(changed))
        if any(item.subject_id == task.id for item in result.flags_cleared):
            results.append((row.weight_min, row.sort, row.id, row, result))
    results.sort(key=lambda item: (item[0], item[1], item[2].int))
    return [
        LeverCandidateOut(
            lever="reduce_task",
            label=f"Drop {row.name} ({row.weight_min}m)",
            params={"subtask_id": str(row.id)},
            effect_text=result.summary,
            clears_flag=True,
            cost_text=f"Remove {row.weight_min} minutes of task scope",
        )
        for weight, _sort, _id, row, result in results
    ]


def task_levers(session: Session, task_id: UUID) -> TaskLeversOut:
    base, _current = snapshot.build(session, now())
    task, _output, flag = _flag_for_task(session, task_id, base)
    if flag is None:
        return TaskLeversOut(task_id=task_id, levers=[])
    levers: list[LeverCandidateOut] = []
    push = _push_deadline_candidate(task, flag, base)
    if push:
        levers.append(push)
    levers.extend(_skip_candidates(task, flag, base))
    make_time = _make_time_candidate(session, task, flag, base)
    if make_time:
        levers.append(make_time)
    levers.extend(_reduce_candidates(session, task, flag, base))
    return TaskLeversOut(task_id=task_id, levers=levers)


def apply_lever(
    actor: ActorContext, session: Session, task_id: UUID, lever: str, params: dict[str, Any]
) -> dict[str, Any]:
    task, _output, flag = _flag_for_task(session, task_id, snapshot.build(session, now())[0])
    if flag is None or lever not in flag.levers:
        raise DecisionError("LEVER_NOT_AVAILABLE", "This lever is not available for the task.", 409)
    preview = task_levers(session, task_id)
    candidate = next(
        (
            item
            for item in preview.levers
            if item.lever == lever
            and (
                lever == "push_deadline"
                or all(params.get(key) == value for key, value in item.params.items())
            )
        ),
        None,
    )
    if candidate is None:
        raise DecisionError("LEVER_NOT_AVAILABLE", "This lever has no applicable action.", 409)
    if lever == "push_deadline":
        if task.deadline is None:
            raise DecisionError("LEVER_NOT_AVAILABLE", "The task has no deadline to push.", 409)
        new_deadline = task.deadline + timedelta(days=7)
        old_deadline = task.deadline.isoformat()
        task_result = tasks.update(actor, session, task.id, TaskPatch(deadline=new_deadline))
        token = undo.register(
            actor,
            session,
            "decision_task",
            {
                "service": "decisions.restore_task",
                "args": {"task_id": str(task.id), "deadline": old_deadline},
            },
            f"Undo deadline change for '{task.title}'",
        )
        return {
            "result": task_result.model_dump(mode="json") if task_result else {},
            "undo": token.model_dump(mode="json"),
        }
    if lever == "skip_habit":
        try:
            habit_id = UUID(str(params["habit_id"]))
            until = datetime.fromisoformat(str(params["until"])).date()
        except (KeyError, ValueError) as exc:
            raise DecisionError(
                "INVALID_LEVER_PARAMS", "The skip lever parameters are invalid."
            ) from exc
        skip_payload = (
            HabitSkipIn(scope="until", until=until) if until else HabitSkipIn(scope="today")
        )
        skip_result = habits.skip(actor, session, habit_id, skip_payload)
        if skip_result is None:
            raise DecisionError("HABIT_NOT_FOUND", f"Habit {habit_id} does not exist.", 404)
        habit_out, skipped, released, consequence, undo_token = skip_result
        return {
            "result": {
                "habit": habit_out.model_dump(mode="json"),
                "skipped": [day.isoformat() for day in skipped],
                "released": [item.model_dump(mode="json") for item in released],
                "consequence": consequence,
            },
            "undo": undo_token.model_dump(mode="json"),
        }
    if lever == "make_time":
        from scheduler.schemas.decisions import DayOverridePutIn

        override_payload = DayOverridePutIn(
            latest_block_end=params["latest_block_end"], reason=f"Make time for {task.title}"
        )
        try:
            override_day = datetime.fromisoformat(str(params["date"])).date()
        except (KeyError, ValueError) as exc:
            raise DecisionError(
                "INVALID_LEVER_PARAMS", "The make-time parameters are invalid."
            ) from exc
        override_result, undo_token = day_overrides.put(
            actor, session, override_day, override_payload
        )
        return {
            "result": override_result.model_dump(mode="json"),
            "undo": undo_token.model_dump(mode="json"),
        }
    if lever == "reduce_task":
        rows = session.scalars(
            select(Subtask).where(Subtask.task_id == task.id).order_by(Subtask.sort, Subtask.id)
        ).all()
        try:
            target = UUID(str(params["subtask_id"]))
        except (KeyError, ValueError) as exc:
            raise DecisionError(
                "INVALID_LEVER_PARAMS", "The reduction parameters are invalid."
            ) from exc
        valid_candidates = {
            str(candidate.params["subtask_id"])
            for candidate in task_levers(session, task.id).levers
            if candidate.lever == "reduce_task"
        }
        if str(target) not in valid_candidates:
            raise DecisionError(
                "LEVER_NOT_AVAILABLE", "That subtask does not clear this flag.", 409
            )
        old_subtasks = [{"id": str(row.id), "dropped": row.dropped} for row in rows]
        old_est_min = task.est_min
        task_patch = TaskPatch(
            subtasks=[
                SubtaskIn(
                    id=row.id,
                    name=row.name,
                    weight_min=row.weight_min,
                    done=row.done,
                    dropped=row.dropped or row.id == target,
                )
                for row in rows
            ]
        )
        task_result = tasks.update(actor, session, task.id, task_patch)
        token = undo.register(
            actor,
            session,
            "decision_task",
            {
                "service": "decisions.restore_task",
                "args": {
                    "task_id": str(task.id),
                    "est_min": old_est_min,
                    "subtasks": old_subtasks,
                },
            },
            f"Undo task reduction for '{task.title}'",
        )
        return {
            "result": task_result.model_dump(mode="json") if task_result else {},
            "undo": token.model_dump(mode="json"),
        }
    raise DecisionError("UNKNOWN_LEVER", "Unknown decision lever.", 422)
