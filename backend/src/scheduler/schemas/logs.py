"""Engine log and entity activity response DTOs (BE-18)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class EngineLogItemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    ts: datetime
    rule: str
    category: str
    title: str
    detail: str
    effect: dict[str, Any]
    actor: str
    is_ai: bool
    auto_approved: bool
    undo_token: str | None = None


class EngineLogListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[EngineLogItemOut]
    next_cursor: str | None
    counts_by_category: dict[str, int]


class ActivityItemOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    ts: datetime
    entity_type: str
    entity_id: UUID | None
    kind: str
    summary: str
    data: dict[str, Any]
    actor: str
    is_ai: bool
    auto_approved: bool


class ActivityListOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ActivityItemOut]
