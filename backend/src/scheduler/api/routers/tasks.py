"""Task create, read and list endpoints (BE-07)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.agent import HeldOut
from scheduler.schemas.tasks import (
    DeferIn,
    ProgressIn,
    StateIn,
    SubtaskToggleOut,
    TaskActionOut,
    TaskDeleteOut,
    TaskIn,
    TaskListOut,
    TaskOut,
    TaskPatch,
)
from scheduler.services import agents
from scheduler.services import tasks as tasks_service
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/tasks", tags=["tasks"])


def _validation_error(error: tasks_service.TaskValidationError) -> DomainError:
    return DomainError(error.code, error.message, error.status, error.details)


def _held(decision: agents.Held) -> JSONResponse:
    """Answer 202 with the proposal id; the row is stored, the schedule is untouched."""
    return JSONResponse(
        status_code=202,
        content=HeldOut(proposal_id=decision.proposal_id).model_dump(mode="json"),
    )


@router.post(
    "",
    response_model=TaskOut,
    status_code=201,
    summary="Create a task",
    description=(
        "Creates a task from the capture sheet or an agent. Vocabulary keys must be enabled "
        "(422 `UNKNOWN_VOCAB`), `est_min` must sit on the slot grid (422 `NOT_ON_GRID`), subtask "
        "weights must add up to the estimate (422 `SUBTASK_WEIGHTS_MISMATCH`) and dependencies "
        "must exist (422 `UNKNOWN_DEPENDENCY`). A missing calendar is inferred only from the "
        "subject's configured default; otherwise it stays unset and `missing_calendar` is "
        "reported in `gates`. Every create records activity and enqueues a replan."
    ),
    responses={
        201: {"description": "The task is stored and returned with its gates."},
        400: {"model": ErrorEnvelope, "description": "The payload failed schema validation."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        422: {"model": ErrorEnvelope, "description": "A task rule rejected the request."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def create_task(
    payload: TaskIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskOut:
    """Validate and persist one task, or hold it when the agent may not auto-approve."""
    decision = agents.gate(
        actor,
        session,
        scope="tasks.create",
        kind="task_create",
        payload=payload.model_dump(mode="json", exclude_unset=True),
        summary=f"Create task '{payload.title}'",
    )
    if isinstance(decision, agents.Held):
        return _held(decision)
    actor = decision
    try:
        return tasks_service.create(actor, session, payload)
    except tasks_service.TaskValidationError as exc:
        raise _validation_error(exc) from exc


@router.get(
    "",
    response_model=TaskListOut,
    summary="List tasks",
    description=(
        "Returns tasks newest-first by the chosen sort plus the tab counters (`all`, `inbox`, "
        "`scheduled`, `overdue`, `backlog`, `done`, `by_agent`, `auto_approved`). Archived tasks "
        "are always excluded and completed tasks drop out after seven days. Filters: `state` "
        "(repeatable), `flagged`, `subject`, `q` (title ILIKE), `created_by=me|agent|any`, "
        "`agent_name`, `auto_approved`, `deadline_before`."
    ),
    responses={
        400: {"model": ErrorEnvelope, "description": "A filter value was invalid."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def list_tasks(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    state: Annotated[list[str] | None, Query(description="Repeat for several states.")] = None,
    flagged: bool | None = None,
    subject: str | None = None,
    q: str | None = None,
    created_by: Annotated[str, Query(pattern="^(me|agent|any)$")] = "any",
    agent_name: str | None = None,
    auto_approved: bool | None = None,
    deadline_before: datetime | None = None,
    sort: Annotated[str, Query(pattern="^(deadline|created|priority)$")] = "deadline",
) -> TaskListOut:
    """Filter and serialise the task list with its counters."""
    del actor
    items, counters = tasks_service.list_tasks(
        session,
        states=state,
        flagged=flagged,
        subject=subject,
        q=q,
        created_by=created_by,
        agent_name=agent_name,
        auto_approved=auto_approved,
        deadline_before=deadline_before,
        sort=sort,
    )
    return TaskListOut(items=items, counts=counters)


@router.get(
    "/{task_id}",
    response_model=TaskOut,
    summary="Read one task",
    description=(
        "Returns the task with its gates, subtasks, dependency states and every active block. "
        "Archived tasks are reported as missing."
    ),
    responses={
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such task exists."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def get_task(
    task_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskOut:
    """Return one task or 404."""
    del actor
    task = tasks_service.get(session, task_id)
    if task is None:
        raise DomainError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    return task


@router.patch(
    "/{task_id}",
    response_model=TaskOut,
    summary="Edit a task",
    description=(
        "Applies only the fields present in the body; an explicit `null` clears a nullable field. "
        "Edits re-run the same rules as creation: vocabulary keys (422 `UNKNOWN_VOCAB`), the slot "
        "grid (422 `NOT_ON_GRID`), subtask weights (422 `SUBTASK_WEIGHTS_MISMATCH`), dependency "
        "existence (422 `UNKNOWN_DEPENDENCY`) and cycles (422 `DEPENDENCY_CYCLE`). `subtasks` uses "
        "replace semantics: send the full list, keeping the `id` of rows you retain. `state` only "
        "moves between `inbox` and `backlog` here (422 `INVALID_TRANSITION`); scheduling and "
        "progress belong to the planner and the action endpoints. Changing `subject_key` "
        "re-infers the calendar only while the current calendar was inferred or absent."
    ),
    responses={
        200: {"description": "The task is stored and returned with its recomputed gates."},
        400: {"model": ErrorEnvelope, "description": "The payload failed schema validation."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such task exists."},
        422: {"model": ErrorEnvelope, "description": "A task rule rejected the edit."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def patch_task(
    task_id: UUID,
    payload: TaskPatch,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskOut:
    """Apply a partial edit to one task."""
    if not payload.model_fields_set:
        raise DomainError("EMPTY_PATCH", "Send at least one field to edit.", 400)
    decision = agents.gate(
        actor,
        session,
        scope="tasks.edit",
        kind="task_edit",
        payload={
            "task_id": str(task_id),
            "patch": payload.model_dump(mode="json", exclude_unset=True),
        },
        summary=f"Edit task {task_id}",
    )
    if isinstance(decision, agents.Held):
        return _held(decision)
    actor = decision
    try:
        task = tasks_service.update(actor, session, task_id, payload)
    except tasks_service.TaskValidationError as exc:
        raise _validation_error(exc) from exc
    if task is None:
        raise DomainError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    return task


@router.delete(
    "/{task_id}",
    response_model=TaskDeleteOut,
    summary="Delete a task",
    description=(
        "Soft-deletes the task (`archived_at`) and returns a 15-second undo token for "
        "`POST /api/v1/undo/{token}`. The next plan removes the task's future blocks with reason "
        "`PRECLEAN_SOURCE_CLOSED`; nothing is deleted from Google Calendar directly here. Deleting "
        "is user-only — an agent token gets 403 `FORBIDDEN_ACTOR`."
    ),
    responses={
        200: {"description": "Archived, with the token that restores it."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        403: {"model": ErrorEnvelope, "description": "Only the user may delete a task."},
        404: {"model": ErrorEnvelope, "description": "No such task exists."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def delete_task(
    task_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskDeleteOut:
    """Archive one task and hand back its undo token."""
    try:
        result = tasks_service.archive(actor, session, task_id)
    except tasks_service.TaskValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    task, undo_token = result
    assert task.archived_at is not None
    return TaskDeleteOut(task_id=task.id, archived_at=task.archived_at, undo=undo_token)


@router.post(
    "/{task_id}/subtasks/{subtask_id}/toggle",
    response_model=SubtaskToggleOut,
    summary="Tick or untick a subtask",
    description=(
        "Flips one subtask of the task and moves `logged_min` by its `weight_min`, so "
        "`remaining_min` drops or rises by exactly that slice (TSK-8) without ever leaving "
        "`0..est_min`. Unticking reverses the minutes. Returns the whole task for the segmented "
        "progress bar plus a 15-second undo token for `POST /api/v1/undo/{token}`. A subtask of "
        "another task is 404 `SUBTASK_NOT_FOUND`; a dropped one is 422 `SUBTASK_DROPPED`."
    ),
    responses={
        200: {"description": "The updated task and the token that reverts the tick."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such task or subtask."},
        422: {"model": ErrorEnvelope, "description": "The subtask cannot be ticked."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def toggle_subtask(
    task_id: UUID,
    subtask_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> SubtaskToggleOut:
    """Flip one subtask and return the recomputed task."""
    try:
        result = tasks_service.toggle_subtask(actor, session, task_id, subtask_id)
    except tasks_service.TaskValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    task, undo_token = result
    return SubtaskToggleOut(task=task, undo=undo_token)


@router.post(
    "/{task_id}/progress",
    response_model=TaskActionOut,
    summary="Log progress",
    description=(
        "Send exactly one of `minutes` (adds to `logged_min`, capped at `est_min`), `done: true` "
        "(finishes the task at its estimate) or `subtask_ids` (ticks those subtasks and adds "
        "their weights). The state settles by TSK-4: `done` once nothing remains, otherwise "
        "`in_progress` while one of its blocks covers now, otherwise `partial` once minutes are "
        "logged. Returns the task and a 15-second undo token that restores minutes, state, "
        "completion time and ticks."
    ),
    responses={
        200: {"description": "Progress recorded; the task reflects the new remaining minutes."},
        400: {"model": ErrorEnvelope, "description": "Send exactly one progress form."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such task or subtask."},
        422: {"model": ErrorEnvelope, "description": "A subtask cannot be ticked."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def log_progress(
    task_id: UUID,
    payload: ProgressIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskActionOut:
    """Record minutes, a completion or ticked subtasks."""
    try:
        result = tasks_service.progress(actor, session, task_id, payload)
    except tasks_service.TaskValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    task, undo_token = result
    return TaskActionOut(task=task, undo=undo_token)


@router.post(
    "/{task_id}/defer",
    response_model=TaskActionOut,
    summary="Defer a task",
    description=(
        "Sets `deferred_until` and asks the planner to drop the task's blocks from that day on — "
        "no penalty and no streak is recorded (HAB-8b). `move_deadline` shifts the deadline by "
        "the same number of days; `replan_now` queues the replan without the debounce. Until the "
        "plan-run service lands (BE-13) the planner is asynchronous, so `plan_run_id` is null "
        "(D-63). Dates in the past are 422 `DEFER_IN_PAST`. Returns a 15-second undo token."
    ),
    responses={
        200: {"description": "Deferred, with the token that reverts the date and deadline."},
        400: {"model": ErrorEnvelope, "description": "The payload failed schema validation."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such task exists."},
        422: {"model": ErrorEnvelope, "description": "The date is in the past."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def defer_task(
    task_id: UUID,
    payload: DeferIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskActionOut:
    """Push a task out of the plan until the requested date."""
    try:
        result = tasks_service.defer(actor, session, task_id, payload)
    except tasks_service.TaskValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    task, undo_token = result
    return TaskActionOut(task=task, undo=undo_token)


@router.post(
    "/{task_id}/state",
    response_model=TaskActionOut,
    summary="Change a task's state",
    description=(
        "User-driven state change through the TSK-3 table: `done`, `skipped`, `backlog` or "
        "`inbox`. Illegal moves are 422 `INVALID_TRANSITION` (for example `done → backlog`; a "
        "finished task is reopened only by the planner). Marking `done` spends the remaining "
        "estimate and stamps `completed_at`; leaving a terminal state clears it. Returns the task "
        "and a 15-second undo token."
    ),
    responses={
        200: {"description": "The state is applied; the task and undo token are returned."},
        401: {"model": ErrorEnvelope, "description": "Authentication is required."},
        404: {"model": ErrorEnvelope, "description": "No such task exists."},
        422: {"model": ErrorEnvelope, "description": "The transition is not allowed."},
        500: {"model": ErrorEnvelope, "description": "An unexpected error occurred."},
    },
)
def change_state(
    task_id: UUID,
    payload: StateIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> TaskActionOut:
    """Move a task to another state the user may set."""
    try:
        result = tasks_service.set_state(actor, session, task_id, payload.state)
    except tasks_service.TaskValidationError as exc:
        raise _validation_error(exc) from exc
    if result is None:
        raise DomainError("TASK_NOT_FOUND", f"Task {task_id} does not exist.", 404)
    task, undo_token = result
    return TaskActionOut(task=task, undo=undo_token)
