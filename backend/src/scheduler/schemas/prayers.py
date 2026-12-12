"""Prayer API shapes (BE-12)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from scheduler.schemas.undo import UndoOut


class PrayerBlockOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: datetime
    end: datetime


class PrayerDriftOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str | None
    reference_at: datetime | None
    drift_min: int | None
    drift_flag: bool
    flags: list[str]


class PrayerOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    label: str
    anchor: datetime
    window: PrayerBlockOut
    block: PrayerBlockOut | None
    state: Literal["normal", "shifted", "qada", "prayed"]
    qada_index: int | None
    drift: PrayerDriftOut
    next: bool
    countdown_min: int | None
    rule: str


class PrayerDayOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    prayers: list[PrayerOut]
    flags: list[str]


class PrayerWeekOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: list[PrayerDayOut]


class PrayerPrayedIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    at: datetime | None = None


class PrayerMoveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: datetime


class PrayerActionOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prayer: PrayerOut
    undo: UndoOut
