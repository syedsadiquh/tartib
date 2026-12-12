"""User-facing placement actions (BE-15)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

from scheduler.schemas.undo import UndoOut


class PlacementBlockOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    kind: str
    title: str
    start: datetime
    end: datetime
    minutes: int
    ref_type: str
    ref_id: UUID
    calendar_color: str
    effort_key: str | None
    priority_key: str | None
    state: str
    pinned: bool
    why: list[str]
    rule: str | None
    compressed_from: int | None = None
    chunk_index: int | None = None
    chunk_count: int | None = None
    overflow: bool = False
    is_ai: bool = False
    is_auto: bool = False
    subtitle: str = ""


class PlacementDetailOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block: PlacementBlockOut
    history: list[dict[str, object]]
    actions: list[str]


class PlacementMoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime | None = None

    @model_validator(mode="after")
    def _aware(self) -> PlacementMoveIn:
        if self.start.tzinfo is None or self.start.utcoffset() is None:
            raise ValueError("start must include a timezone offset")
        if self.end is not None and (self.end.tzinfo is None or self.end.utcoffset() is None):
            raise ValueError("end must include a timezone offset")
        return self


class PlacementCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID | None = None
    habit_id: UUID | None = None
    start: datetime
    end: datetime

    @model_validator(mode="after")
    def _one_ref_and_aware(self) -> PlacementCreateIn:
        if (self.task_id is None) == (self.habit_id is None):
            raise ValueError("send exactly one of task_id or habit_id")
        if (
            self.start.tzinfo is None
            or self.start.utcoffset() is None
            or self.end.tzinfo is None
            or self.end.utcoffset() is None
        ):
            raise ValueError("start and end must include timezone offsets")
        if self.end <= self.start:
            raise ValueError("end must be later than start")
        return self


class PlacementActionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block: PlacementBlockOut | None = None
    undo: UndoOut


class PlacementProgressIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minutes: Literal[15, 30]
