"""Request and response bodies for capture and bulk import (BE-22, CAP-1..8)."""

from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from scheduler.schemas.capture import DraftRow


class CaptureParseIn(BaseModel):
    """One line to read, optionally with the model's second opinion (CAP-7)."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    use_llm: bool = Field(default=False, description="Only used when `llm.enabled` is true.")


class CaptureParseOut(BaseModel):
    """The draft row plus whether the model was asked and what it said if not."""

    draft: DraftRow
    llm_used: bool = False
    llm_error: str | None = None


class DraftPatch(BaseModel):
    """An edit to one draft row; only the fields sent change (like `TaskPatch`)."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = None
    est_min: int | None = Field(default=None, gt=0)
    priority_key: str | None = None
    deadline: date | None = None
    subject_key: str | None = None
    calendar_id: UUID | None = None
    effort_key: str | None = None
    split_key: str | None = None
    include: bool | None = Field(default=None, description="Unticked rows are skipped by a commit.")


class BatchStats(BaseModel):
    """The numbers the review table's header shows before anything is written."""

    parsed: int
    complete: int = Field(description="Rows with an estimate, a priority and a calendar.")
    missing_est: int
    no_calendar: int
    will_schedule: int = Field(description="Complete rows the planner can place.")
    will_flag: int = Field(description="Rows that land in the inbox needing a decision.")
    dependencies: int


class ImportBatchOut(BaseModel):
    """A stored paste and its rows."""

    id: UUID
    source: str
    status: str
    rows: list[DraftRow]
    stats: BatchStats


class BulkParseIn(BaseModel):
    """`mode: parse` — store a paste as a draft batch and return the review table."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["parse"]
    text: str = Field(min_length=1, max_length=40000)
    source: Literal["nl", "bulk"] = "bulk"


class BatchCommitIn(BaseModel):
    """Commit the included rows — or exactly `rows` — into tasks."""

    model_config = ConfigDict(extra="forbid")

    rows: list[int] | None = Field(
        default=None, description="Row numbers to commit; omitted means every included row."
    )
    then_plan: bool = Field(default=False, description="Run the planner after committing.")


class BulkCommitIn(BaseModel):
    """`mode: commit` — the agent's one-shot path: rows in, tasks out (CAP-4, AGT-5, AGT-11)."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["commit"]
    rows: list[DraftRow] = Field(
        min_length=1, description="Draft rows; `row` numbers must be unique."
    )


class RowResult(BaseModel):
    """What happened to one row at commit time (AGT-5: per-row, never all-or-nothing)."""

    row: int
    status: Literal["created", "rejected"]
    task_id: UUID | None = None
    reason: str | None = Field(default=None, description="The error code when rejected.")


class BatchCommitOut(BaseModel):
    """Per-row results, and the plan run when `then_plan` was asked for."""

    batch_id: UUID
    status: str
    results: list[RowResult]
    plan_run_id: UUID | None = None


class BulkCommitOut(BaseModel):
    """Either the per-row outcomes, or the proposal the owner must approve first."""

    status: Literal["created", "held"]
    results: list[RowResult] = Field(default_factory=list)
    proposal_id: UUID | None = Field(
        default=None, description="Set when the token may not auto-approve bulk creation."
    )
    batch_id: UUID | None = Field(
        default=None, description="The review batch stored beside a held proposal (CAP-4 parity)."
    )
