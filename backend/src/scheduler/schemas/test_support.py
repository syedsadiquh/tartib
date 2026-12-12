"""Contracts for test-environment-only support routes."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator


class TestClockIn(BaseModel):
    """Set the process clock to an explicit timezone-aware instant."""

    model_config = ConfigDict(extra="forbid")

    now: datetime

    @field_validator("now")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("now must include a timezone offset")
        return value


class TestClockOut(BaseModel):
    """Confirmed frozen instant."""

    now: datetime


class TestSeedOut(BaseModel):
    """Confirmed named scenario load."""

    scenario: str
    seeded: bool
