"""Inbound sync request and response bodies (IN-05)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SyncIn(BaseModel):
    """Sync every routed calendar, or just one."""

    model_config = ConfigDict(extra="forbid")

    calendar_id: UUID | None = Field(
        default=None, description="Omit to sync every enabled calendar the app reads or writes."
    )


class SyncOut(BaseModel):
    """What the pass touched, so the UI can say why the plan changed."""

    calendars: int
    events: int
    changed: int
    owned: int
    orphans: int
    replan_queued: bool
