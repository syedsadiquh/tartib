"""Habit request and response shapes (BE-10)."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from scheduler.schemas.common import PlacementBrief
from scheduler.schemas.undo import UndoOut

#: Alias so a model field named ``date`` does not shadow the type inside its class body.
DateValue = date


class HabitIn(BaseModel):
    """Everything a caller may set when creating a habit (HAB-1)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    weekdays: list[int] = Field(min_length=1)
    ideal_min: int = Field(gt=0)
    min_min: int | None = Field(default=None, gt=0)
    not_before: time | None = None
    not_after: time | None = None
    ideal_time: time | None = None
    priority_key: str | None = None
    compressible: bool | None = None
    calendar_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned

    @field_validator("weekdays")
    @classmethod
    def _iso_weekdays(cls, value: list[int]) -> list[int]:
        if any(day < 1 or day > 7 for day in value):
            raise ValueError("weekdays are ISO weekday numbers 1..7")
        return sorted(set(value))


class HabitPatch(BaseModel):
    """Every field optional; only the ones sent are applied (`exclude_unset`)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    weekdays: list[int] | None = Field(default=None, min_length=1)
    ideal_min: int | None = Field(default=None, gt=0)
    min_min: int | None = Field(default=None, gt=0)
    not_before: time | None = None
    not_after: time | None = None
    ideal_time: time | None = None
    priority_key: str | None = None
    compressible: bool | None = None
    calendar_id: UUID | None = None

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned

    @field_validator("weekdays")
    @classmethod
    def _iso_weekdays(cls, value: list[int] | None) -> list[int] | None:
        if value is None:
            return None
        if any(day < 1 or day > 7 for day in value):
            raise ValueError("weekdays are ISO weekday numbers 1..7")
        return sorted(set(value))


class HabitTodayOut(BaseModel):
    """Today's occurrence of a habit, with its block when the planner placed one."""

    model_config = ConfigDict(extra="forbid")

    date: date
    occurrence_state: Literal["scheduled", "done", "skipped", "missed"] | None = None
    planned_min: int | None = None
    actual_min: int = 0
    compressed_min: int = 0
    block: PlacementBrief | None = None


class HabitOut(BaseModel):
    """A habit with its streak state and today's occurrence."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    weekdays: list[int]
    ideal_min: int
    min_min: int
    not_before: time
    not_after: time
    ideal_time: time | None
    priority_key: str
    compressible: bool
    calendar_id: UUID | None
    state: str
    streak_current: int
    streak_best: int
    consecutive_skips: int
    skip_warning: bool
    compressions_this_week: int
    is_hard: bool
    today: HabitTodayOut
    active_from: date
    ended_at: datetime | None
    archived_at: datetime | None
    created_by: str
    created_auto_approved: bool
    updated_by: str
    updated_auto_approved: bool
    is_ai: bool
    is_auto: bool
    created_at: datetime
    updated_at: datetime


class HabitListOut(BaseModel):
    """Habits grouped by state, as the habits screen renders them."""

    model_config = ConfigDict(extra="forbid")

    active: list[HabitOut]
    ended: list[HabitOut]
    archived: list[HabitOut]
    counts: dict[str, int]


class HabitOccurrenceOut(BaseModel):
    """One decided or scheduled occurrence with its minutes."""

    model_config = ConfigDict(extra="forbid")

    date: DateValue
    state: Literal["scheduled", "done", "skipped", "missed"]
    planned_min: int | None
    actual_min: int
    compressed_min: int
    skip_batch_id: UUID | None
    decided_at: datetime | None
    decided_by: str | None


class HabitLogIn(BaseModel):
    """A tick, a minutes increment, or both; the date defaults to today (HAB-5)."""

    model_config = ConfigDict(extra="forbid")

    minutes: int | None = Field(default=None, gt=0)
    done: bool | None = None
    date: DateValue | None = None


class HabitLogOut(BaseModel):
    """The habit after a log, the occurrence touched and the token that reverts it."""

    model_config = ConfigDict(extra="forbid")

    habit: HabitOut
    occurrence: HabitOccurrenceOut
    undo: UndoOut


class HabitSkipIn(BaseModel):
    """`today` skips one occurrence; `until` skips every due date up to that day (HAB-6)."""

    model_config = ConfigDict(extra="forbid")

    scope: Literal["today", "until"]
    until: date | None = None

    @model_validator(mode="after")
    def _until_required(self) -> HabitSkipIn:
        if self.scope == "until" and self.until is None:
            raise ValueError("until is required when scope is 'until'")
        if self.scope == "today" and self.until is not None:
            raise ValueError("until is only valid when scope is 'until'")
        return self


class FreedIntervalOut(BaseModel):
    """A block the pause releases, reported so the UI can show the payoff (HAB-12)."""

    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime


class HabitSkipOut(BaseModel):
    """The habit after skipping, what was skipped and freed, and the undo token."""

    model_config = ConfigDict(extra="forbid")

    habit: HabitOut
    skipped: list[date]
    released: list[FreedIntervalOut]
    consequence: str
    undo: UndoOut


class HabitSkipPreviewOut(BaseModel):
    """HAB-8a: the consequence of a pause, stated before the user confirms it."""

    model_config = ConfigDict(extra="forbid")

    until: DateValue
    occurrences_in_span: int
    will_end_streak: bool
    ends_on: DateValue | None
    streak_now: int
    frees: list[FreedIntervalOut]
    message: str


class HabitReactivateIn(BaseModel):
    """Does the reactivated habit resume today or tomorrow (HAB-10)?"""

    model_config = ConfigDict(extra="forbid")

    start: Literal["today", "tomorrow"] = "today"
