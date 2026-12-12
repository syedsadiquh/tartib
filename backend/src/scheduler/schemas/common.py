"""Shared response shapes reused across routers (04-backend-api §0.6)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FlagOut(BaseModel):
    """Why a task could not be fully placed, mirrored from the engine's flag."""

    model_config = ConfigDict(extra="forbid")

    code: str
    detail: str
    short_min: int | None = None
    raised_at: datetime | None = None
    levers: list[str] = []


class PlacementBrief(BaseModel):
    """One calendar block the app owns, without its Google identifiers."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    kind: str
    start: datetime
    end: datetime
    minutes: int
    calendar_id: UUID
    calendar_color: str
    pinned: bool
    chunk_index: int | None = None
    chunk_count: int | None = None


class SubtaskOut(BaseModel):
    """A subtask row, including its completion and drop state."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    weight_min: int
    sort: int
    done: bool
    dropped: bool


class DepOut(BaseModel):
    """A dependency's identity and whether it still blocks placement."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    title: str
    state: str
    fully_placed: bool
