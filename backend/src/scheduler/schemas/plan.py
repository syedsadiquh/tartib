"""Plan proposal API shapes (BE-13)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class IntervalOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime


class ChangeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: Literal["create", "move", "resize", "delete"]
    group_key: str
    ref_type: str
    ref_id: UUID
    placement_id: UUID | None
    block_kind: str
    title: str
    from_interval: IntervalOut | None
    to_interval: IntervalOut | None
    cross_day: bool
    delta_min: int
    rule: str
    reason: str
    why: list[str]
    classification: Literal["safe", "ask"]
    requires: list[str]
    meta: dict[str, Any]


class FlagOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    subject_type: str
    subject_id: UUID
    title: str
    detail: str
    needed_min: int | None
    placed_min: int | None
    available_before_shrink_min: int | None
    shrink_gained_min: int | None
    short_min: int | None
    deadline: datetime | None
    levers: list[str]
    blocked_by: list[UUID]


class PlanSummaryOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    create: int = Field(ge=0)
    move: int = Field(ge=0)
    resize: int = Field(ge=0)
    delete: int = Field(ge=0)
    safe: int = Field(ge=0)
    ask: int = Field(ge=0)
    flags: int = Field(ge=0)


class PlanRunOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: Literal["running", "proposed", "applied", "rejected", "superseded", "failed", "empty"]
    trigger: str
    started_at: datetime
    changes: list[ChangeOut]
    flags: list[FlagOut]
    summary: PlanSummaryOut
    auto_applied_count: int = 0
    error: str | None = None


class PlanRunIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drop_hints: bool = False


class PlanRejectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_run_id: UUID
    change_ids: list[str] | None = None


class PlanApplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_run_id: UUID
    accept: list[str] = Field(min_length=1)
    overrides: dict[str, IntervalOut] = Field(default_factory=dict)
    confirm: bool


class PlanRunsOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    runs: list[PlanRunOut]
