"""Draft rows for natural-language capture and bulk import (BE-22, CAP-1..8).

A draft row is what the parser *thinks* the owner meant, field by field, plus everything it
could not decide. The review table shows it, the owner corrects it, and only then does a
commit turn rows into tasks — so the shape carries both the answer and its doubt.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DraftRow(BaseModel):
    """One parsed line: the fields it filled, the ones it could not, and why."""

    model_config = ConfigDict(extra="forbid")

    row: int = Field(description="1-based position in the paste; dependencies refer to it.")
    title: str
    est_min: int | None = Field(default=None, description="On the slot grid; `null` when absent.")
    est_source: str | None = Field(
        default=None, description="`parsed`, `last_similar`, or `null` when there is no estimate."
    )
    priority_key: str | None = None
    deadline: date | None = Field(default=None, description="Local date; the time is the default.")
    subject_key: str | None = None
    calendar_id: UUID | None = None
    calendar_inferred: bool = Field(
        default=False, description="True when the subject's default set it, never a guess."
    )
    effort_key: str | None = None
    split_key: str | None = None
    depends_on_rows: list[int] = Field(default_factory=list)
    depends_on_task_ids: list[UUID] = Field(default_factory=list)
    notes: str = ""
    issues: list[str] = Field(
        default_factory=list,
        description="`missing_estimate`, `no_calendar`, `unknown_unit`; the review table's flags.",
    )
    include: bool = Field(default=True, description="Unticked rows are skipped by a commit.")


class DraftOut(BaseModel):
    """One parsed line for the capture screen's chips — nothing is stored."""

    draft: DraftRow
