"""Calendars, their routing flags and the routing table (IN-03, SET-2..4)."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CalendarOut(BaseModel):
    """One discovered calendar with its per-calendar routing rules."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    google_calendar_id: str
    summary: str
    label: str | None = None
    color: str
    access_role: str
    read_meetings: bool
    writable: bool
    treat_as_busy: bool
    enabled: bool


class CalendarPatchIn(BaseModel):
    """SET-2: the owner decides which calendars feed meetings and which may be written."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, max_length=200)
    read_meetings: bool | None = None
    writable: bool | None = None
    treat_as_busy: bool | None = None
    enabled: bool | None = None


class DiscoveryOut(BaseModel):
    """What one discovery pass changed."""

    calendars: int
    created: int
    updated: int
    resolved: dict[str, str] = Field(
        default_factory=dict,
        description="Names that resolved to a calendar id, keyed by route or `subject:<key>`.",
    )


RoutingKind = Literal["prayers", "qada", "habits", "subject"]


class RoutingRowOut(BaseModel):
    """One row of the routing table: a block kind or a subject, and its calendar."""

    kind: RoutingKind
    key: str
    label: str
    calendar_id: UUID | None = None
    calendar_name: str | None = Field(
        default=None, description="`null` while the route is unresolved (shown as unrouted)."
    )
