"""Decision center and day-override DTOs (BE-16)."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from scheduler.schemas.undo import UndoOut


class DecisionFlagOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group: Literal["overload", "needs_fields", "blocked", "prayer"]
    code: str
    subject_type: str
    subject_id: UUID
    title: str
    detail: str
    needed_min: int | None
    placed_min: int | None
    short_min: int | None
    deadline: datetime | None
    levers: list[str]
    blocked_by: list[UUID]


class DecisionsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    flags: list[DecisionFlagOut]
    import_batches_pending: int
    agent_proposals_pending: int
    counts: dict[str, int]


class LeverCandidateOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lever: Literal["push_deadline", "skip_habit", "make_time", "reduce_task"]
    label: str
    params: dict[str, Any]
    effect_text: str
    clears_flag: bool
    cost_text: str


class TaskLeversOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID
    levers: list[LeverCandidateOut]


class LeverIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lever: Literal["push_deadline", "skip_habit", "make_time", "reduce_task"]
    params: dict[str, Any] = Field(default_factory=dict)


class LeverOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: dict[str, Any]
    undo: UndoOut | None = None


class DayOverrideOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    earliest_block: time | None
    latest_block_end: time | None
    reason: str
    created_by: str


class DayOverridePutIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    earliest_block: time | None = None
    latest_block_end: time | None = None
    reason: str = ""

    @model_validator(mode="after")
    def ordered(self) -> DayOverridePutIn:
        if (
            self.earliest_block is not None
            and self.latest_block_end is not None
            and self.earliest_block >= self.latest_block_end
        ):
            raise ValueError("earliest_block must be before latest_block_end")
        return self


class DayOverrideListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[DayOverrideOut]


class DayOverrideMutationOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    override: DayOverrideOut
    undo: UndoOut


class DayOverrideDeleteOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deleted: bool
    undo: UndoOut
