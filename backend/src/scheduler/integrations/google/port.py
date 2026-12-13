"""Typed boundary between scheduler services and Google Calendar."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from typing import Protocol
from zoneinfo import ZoneInfo


class GoogleApiError(RuntimeError):
    """A sanitized Google API failure with retry information for the caller."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status
        self.reason = reason
        self.retryable = status in {429, 500, 502, 503, 504}


@dataclass(frozen=True, slots=True)
class CalendarInfo:
    """Calendar identity and role information needed for routing decisions."""

    id: str
    summary: str
    color: str | None
    access_role: str
    primary: bool = False


@dataclass(frozen=True, slots=True)
class EventRef:
    """Stable provider identity returned by an event write."""

    id: str
    etag: str | None


@dataclass(frozen=True, slots=True)
class CalendarEvent:
    """Normalized event data returned by the provider, including app ownership metadata."""

    id: str
    etag: str | None
    summary: str
    description: str
    start_at: datetime | None
    end_at: datetime | None
    all_day: bool
    transparency: str
    response_status: str | None
    status: str
    private: dict[str, str] = field(default_factory=dict)
    #: Set on every instance of a recurring event (Google's ``recurringEventId``).
    recurring_event_id: str | None = None


@dataclass(frozen=True, slots=True)
class EventPage:
    """All events from a paginated read and its next incremental sync token."""

    events: tuple[CalendarEvent, ...]
    next_sync_token: str | None


@dataclass(frozen=True, slots=True)
class EventBody:
    """An app-owned event write in the calendar's configured timezone."""

    summary: str
    description: str
    start: datetime
    end: datetime
    tz: ZoneInfo
    color_id: str | None = None
    transparency: str = "opaque"
    group_key: str = ""
    placement_id: str = ""
    block_kind: str = ""
    fingerprint: str = ""

    def __post_init__(self) -> None:
        for name, value in (("start", self.start), ("end", self.end)):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"EventBody.{name} must be timezone-aware")
        if self.end <= self.start:
            raise ValueError("EventBody.end must be later than start")

    @staticmethod
    def fingerprint_for(start: datetime, end: datetime) -> str:
        """Compute IN-04's ownership fingerprint for the exact written times."""
        import hashlib

        return hashlib.sha1(f"{start.isoformat()}|{end.isoformat()}".encode()).hexdigest()[:16]

    def as_google_json(self) -> dict[str, object]:
        """Return the event resource accepted by Google Calendar's events API."""
        private = {
            "sch_app": "1",
            "sch_key": self.group_key,
            "sch_pid": self.placement_id,
            "sch_kind": self.block_kind,
            "sch_fp": self.fingerprint or self.fingerprint_for(self.start, self.end),
        }
        result: dict[str, object] = {
            "summary": self.summary,
            "description": self.description,
            "start": {"dateTime": self.start.isoformat(), "timeZone": self.tz.key},
            "end": {"dateTime": self.end.isoformat(), "timeZone": self.tz.key},
            "transparency": self.transparency,
            "reminders": {"useDefault": False},
            "extendedProperties": {"private": private},
        }
        if self.color_id is not None:
            result["colorId"] = self.color_id
        return result


@dataclass(frozen=True, slots=True)
class WatchHandle:
    """A Google push channel we opened, as the provider described it."""

    channel_id: str
    resource_id: str
    expires_at: datetime


class CalendarPort(Protocol):
    """Operations used by sync and the single calendar writer."""

    def list_calendars(self) -> list[CalendarInfo]: ...

    def list_events(
        self,
        cal_id: str,
        *,
        sync_token: str | None,
        time_min: datetime | None,
        time_max: datetime | None,
    ) -> EventPage: ...

    def insert_event(self, cal_id: str, ev: EventBody) -> EventRef: ...

    def patch_event(self, cal_id: str, event_id: str, ev: EventBody) -> EventRef: ...

    def delete_event(self, cal_id: str, event_id: str) -> None: ...

    def move_event(self, src_cal: str, event_id: str, dst_cal: str) -> EventRef: ...

    def watch_events(
        self,
        cal_id: str,
        *,
        channel_id: str,
        address: str,
        token: str,
        ttl_seconds: int,
    ) -> WatchHandle:
        """Open an ``events.watch`` channel for ``cal_id`` (IN-15)."""
        ...

    def stop_channel(self, channel_id: str, resource_id: str) -> None:
        """Close a push channel; an already-expired channel is not an error."""
        ...


def event_datetime(value: dict[str, str] | None, tz: ZoneInfo) -> tuple[datetime | None, bool]:
    """Normalize either Google's dateTime or all-day date event representation."""
    if value is None:
        return None, False
    date_time = value.get("dateTime")
    if date_time is not None:
        parsed = datetime.fromisoformat(date_time.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("Google dateTime value did not include an offset")
        return parsed, False
    event_date = value.get("date")
    if event_date is None:
        raise ValueError("Google event omitted its date/dateTime value")
    return datetime.combine(date.fromisoformat(event_date), time.min, tz), True
