"""Task request and response shapes (BE-07)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from scheduler.schemas.common import DepOut, FlagOut, PlacementBrief, SubtaskOut
from scheduler.schemas.undo import UndoOut


class RecurrenceIn(BaseModel):
    """Template rule materialised into plain instances by the worker (D-20)."""

    model_config = ConfigDict(extra="forbid")

    freq: Literal["daily", "weekly"]
    interval: int = Field(default=1, ge=1)
    weekdays: list[int] | None = None
    until: date | None = None
    count: int | None = Field(default=None, ge=1)

    @field_validator("weekdays")
    @classmethod
    def _valid_weekdays(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(day < 1 or day > 7 for day in value):
            raise ValueError("weekdays are ISO weekday numbers 1..7")
        return sorted(set(value))


class SubtaskIn(BaseModel):
    """One weighted slice of a task; weights must sum to the estimate."""

    model_config = ConfigDict(extra="forbid")

    id: UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    weight_min: int = Field(gt=0)
    done: bool = False
    dropped: bool = False


class TaskIn(BaseModel):
    """Everything a caller may set when creating a task."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    notes: str = ""
    est_min: int | None = Field(default=None, gt=0)
    priority_key: str | None = None
    deadline: datetime | None = None
    effort_key: str | None = None
    split_key: str | None = None
    subject_key: str | None = None
    calendar_id: UUID | None = None
    min_chunk_min: int | None = Field(default=None, ge=5)
    depends_on: list[UUID] = []
    subtasks: list[SubtaskIn] = []
    deferred_until: date | None = None
    recurrence: RecurrenceIn | None = None
    state: Literal["inbox", "backlog"] = "inbox"

    @field_validator("title")
    @classmethod
    def _trim_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned

    @field_validator("deadline")
    @classmethod
    def _deadline_is_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("deadline must include a timezone offset")
        return value


class TaskPatch(BaseModel):
    """Every field optional; only the ones sent are applied (`exclude_unset`).

    An explicit `null` clears a nullable field — sending `{"deadline": null}` removes the
    deadline, while omitting `deadline` leaves it alone.
    """

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = None
    est_min: int | None = Field(default=None, gt=0)
    priority_key: str | None = None
    deadline: datetime | None = None
    effort_key: str | None = None
    split_key: str | None = None
    subject_key: str | None = None
    calendar_id: UUID | None = None
    min_chunk_min: int | None = Field(default=None, ge=5)
    depends_on: list[UUID] | None = None
    subtasks: list[SubtaskIn] | None = None
    deferred_until: date | None = None
    recurrence: RecurrenceIn | None = None
    state: Literal["inbox", "backlog"] | None = None

    @field_validator("title")
    @classmethod
    def _trim_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned

    @field_validator("deadline")
    @classmethod
    def _deadline_is_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("deadline must include a timezone offset")
        return value


class TaskOut(BaseModel):
    """A task with its gates, dependencies, subtasks and current blocks."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str
    notes: str
    est_min: int | None
    priority_key: str | None
    deadline: datetime | None
    effort_key: str | None
    split_key: str
    subject_key: str | None
    calendar_id: UUID | None
    calendar_inferred: bool
    min_chunk_min: int | None
    state: str
    logged_min: int
    remaining_min: int | None
    completed_at: datetime | None
    deferred_until: date | None
    flag: FlagOut | None
    gates: list[str]
    subtasks: list[SubtaskOut]
    depends_on: list[DepOut]
    placements: list[PlacementBrief]
    next_block: PlacementBrief | None
    created_by: str
    created_auto_approved: bool
    updated_by: str
    updated_auto_approved: bool
    is_ai: bool
    is_auto: bool
    source: str
    created_at: datetime
    updated_at: datetime


class TaskCounts(BaseModel):
    """Tab counters for `GET /api/v1/tasks`."""

    model_config = ConfigDict(extra="forbid")

    all: int
    inbox: int
    scheduled: int
    overdue: int
    backlog: int
    done: int
    by_agent: int
    auto_approved: int


class TaskListOut(BaseModel):
    """One page of tasks plus the counters the task list tabs need."""

    model_config = ConfigDict(extra="forbid")

    items: list[TaskOut]
    counts: TaskCounts
    next_cursor: str | None = None


class TaskCreateOut(BaseModel):
    """A created task together with its activity summary."""

    model_config = ConfigDict(extra="forbid")

    task: TaskOut
    details: dict[str, Any] = {}


class TaskDeleteOut(BaseModel):
    """A soft-deleted task and the token that restores it."""

    model_config = ConfigDict(extra="forbid")

    task_id: UUID
    archived_at: datetime
    undo: UndoOut


class SubtaskToggleOut(BaseModel):
    """The task after one subtask toggle, plus the token that reverts it."""

    model_config = ConfigDict(extra="forbid")

    task: TaskOut
    undo: UndoOut


class ProgressIn(BaseModel):
    """Exactly one way to report progress: minutes, a completion, or subtasks ticked."""

    model_config = ConfigDict(extra="forbid")

    minutes: int | None = Field(default=None, gt=0)
    done: bool | None = None
    subtask_ids: list[UUID] | None = None

    @model_validator(mode="after")
    def _one_way(self) -> ProgressIn:
        sent = [
            self.minutes is not None,
            self.done is not None,
            self.subtask_ids is not None,
        ]
        if sum(sent) != 1:
            raise ValueError("send exactly one of minutes, done or subtask_ids")
        if self.done is False:
            raise ValueError("done may only be true; use minutes or subtasks to add progress")
        return self


class DeferIn(BaseModel):
    """Push a task out of the plan until `until`, optionally shifting its deadline."""

    model_config = ConfigDict(extra="forbid")

    until: date
    move_deadline: bool = False
    replan_now: bool = False


class StateIn(BaseModel):
    """A user-driven state change (TSK-3)."""

    model_config = ConfigDict(extra="forbid")

    state: Literal["done", "skipped", "backlog", "inbox"]


class TaskActionOut(BaseModel):
    """The task after an action, its undo token and, when replanned, the plan run."""

    model_config = ConfigDict(extra="forbid")

    task: TaskOut
    undo: UndoOut
    plan_run_id: UUID | None = None
