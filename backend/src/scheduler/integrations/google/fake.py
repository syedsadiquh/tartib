"""In-memory CalendarPort fake with deterministic IDs, sync tokens and injected failures."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from scheduler.clock import now
from scheduler.integrations.google.port import (
    CalendarEvent,
    CalendarInfo,
    EventBody,
    EventPage,
    EventRef,
    GoogleApiError,
    WatchHandle,
    event_datetime,
)


class FakeCalendarPort:
    """A small Google Calendar model suitable for API, writer and sync tests."""

    def __init__(
        self,
        calendars: list[CalendarInfo] | None = None,
        *,
        tz: ZoneInfo | None = None,
        id_prefix: str = "fake-event",
    ) -> None:
        self._id_prefix = id_prefix
        self._calendars = {
            item.id: item
            for item in (
                calendars
                or [
                    CalendarInfo(
                        id="work-calendar",
                        summary="Work",
                        color="#7986CB",
                        access_role="reader",
                    ),
                    CalendarInfo(
                        id="prayers-calendar",
                        summary="Prayers",
                        color="#33B679",
                        access_role="owner",
                    ),
                    CalendarInfo(
                        id="learnings-calendar",
                        summary="Learnings",
                        color="#8E24AA",
                        access_role="owner",
                    ),
                    CalendarInfo(
                        id="family-calendar",
                        summary="Family",
                        color="#E67C73",
                        access_role="owner",
                    ),
                    CalendarInfo(
                        id="fun-calendar",
                        summary="Fun/Entertainment/Trips",
                        color="#F6BF26",
                        access_role="owner",
                    ),
                    CalendarInfo(
                        id="arabic-calendar",
                        summary="Arabic",
                        color="#039BE5",
                        access_role="owner",
                    ),
                    CalendarInfo(
                        id="tasks-calendar",
                        summary="Tasks & Todos",
                        color="#4285F4",
                        access_role="owner",
                    ),
                ]
            )
        }
        self._events: dict[str, dict[str, tuple[CalendarEvent, int]]] = {
            calendar_id: {} for calendar_id in self._calendars
        }
        self._tz = tz or ZoneInfo("UTC")
        self._version = 0
        self._next_event_id = 1
        self._failures: dict[str, int] = {}
        #: Waves of push channels this fake was asked to open, in order (IN-15).
        self.watches: list[WatchHandle] = []
        #: The raw arguments of each ``events.watch`` call, for assertions.
        self.watch_requests: list[dict[str, str]] = []
        #: Channels closed through ``channels.stop``, as ``(channel_id, resource_id)``.
        self.stopped_channels: list[tuple[str, str]] = []

    def adopt_event(self, cal_id: str, event_id: str, ev: EventBody) -> None:
        """Materialise a DB-referenced event the fake never saw (dev reloads).

        The fake lives in memory, so a `--reload` restarts it empty while the
        database still holds placements pointing at ids it handed out earlier
        (`fake-event-1`). Without this, every move of a pre-reload block fails
        with "The Google event could not be read."
        """
        if cal_id not in self._calendars or event_id in self._events.get(cal_id, {}):
            return
        etag = "1"
        self._changed(self._from_body(event_id, etag, ev), cal_id)

    def add_calendar(self, calendar: CalendarInfo) -> None:
        """Add or replace a fake calendar without changing existing events."""
        self._calendars[calendar.id] = calendar
        self._events.setdefault(calendar.id, {})

    def fail_next(self, n: int, op: str) -> None:
        """Fail the next n calls to an operation with a retryable 503."""
        if n < 1:
            raise ValueError("failure count must be positive")
        self._failures[op] = self._failures.get(op, 0) + n

    def _before(self, op: str) -> None:
        count = self._failures.get(op, 0)
        if count:
            self._failures[op] = count - 1
            raise GoogleApiError(503, f"Fake Google failure during {op}")

    def _require_calendar(self, cal_id: str) -> None:
        if cal_id not in self._calendars:
            raise GoogleApiError(404, f"Calendar {cal_id} was not found")

    def _changed(self, event: CalendarEvent, calendar_id: str) -> None:
        self._version += 1
        self._events[calendar_id][event.id] = (event, self._version)

    def list_calendars(self) -> list[CalendarInfo]:
        self._before("list_calendars")
        return [self._calendars[key] for key in sorted(self._calendars)]

    def list_events(
        self,
        cal_id: str,
        *,
        sync_token: str | None,
        time_min: datetime | None,
        time_max: datetime | None,
    ) -> EventPage:
        self._before("list_events")
        self._require_calendar(cal_id)
        try:
            version = int(sync_token) if sync_token is not None else 0
        except ValueError as exc:
            raise GoogleApiError(410, "SYNC_TOKEN_EXPIRED") from exc
        if version > self._version:
            raise GoogleApiError(410, "SYNC_TOKEN_EXPIRED")
        events: list[CalendarEvent] = []
        for event, changed_at in self._events[cal_id].values():
            if sync_token is not None and changed_at <= version:
                continue
            if (
                event.status != "cancelled"
                and time_min is not None
                and event.end_at is not None
                and event.end_at <= time_min
            ):
                continue
            if (
                event.status != "cancelled"
                and time_max is not None
                and event.start_at is not None
                and event.start_at >= time_max
            ):
                continue
            events.append(event)
        events.sort(
            key=lambda event: (
                event.start_at is None,
                event.start_at or datetime.max.replace(tzinfo=self._tz),
                event.id,
            )
        )
        return EventPage(tuple(events), str(self._version))

    def _from_body(self, event_id: str, etag: str, ev: EventBody) -> CalendarEvent:
        body = ev.as_google_json()
        start_value = body["start"]
        end_value = body["end"]
        assert isinstance(start_value, dict) and isinstance(end_value, dict)
        start_at, _start_all_day = event_datetime(start_value, ev.tz)
        end_at, _end_all_day = event_datetime(end_value, ev.tz)
        extended = body["extendedProperties"]
        assert isinstance(extended, dict)
        private = extended["private"]
        assert isinstance(private, dict)
        return CalendarEvent(
            id=event_id,
            etag=etag,
            summary=ev.summary,
            description=ev.description,
            start_at=start_at,
            end_at=end_at,
            all_day=False,
            transparency=ev.transparency,
            response_status=None,
            status="confirmed",
            private={str(key): str(value) for key, value in private.items()},
        )

    def insert_event(self, cal_id: str, ev: EventBody) -> EventRef:
        self._before("insert_event")
        self._require_calendar(cal_id)
        event_id = f"{self._id_prefix}-{self._next_event_id}"
        self._next_event_id += 1
        etag = "1"
        self._changed(self._from_body(event_id, etag, ev), cal_id)
        return EventRef(event_id, etag)

    def patch_event(self, cal_id: str, event_id: str, ev: EventBody) -> EventRef:
        self._before("patch_event")
        self._require_calendar(cal_id)
        previous = self._events[cal_id].get(event_id)
        if previous is None or previous[0].status == "cancelled":
            raise GoogleApiError(404, "Event was not found")
        etag = str(int(previous[0].etag or "0") + 1)
        self._changed(self._from_body(event_id, etag, ev), cal_id)
        return EventRef(event_id, etag)

    def delete_event(self, cal_id: str, event_id: str) -> None:
        self._before("delete_event")
        self._require_calendar(cal_id)
        previous = self._events[cal_id].get(event_id)
        if previous is None or previous[0].status == "cancelled":
            return
        self._changed(replace(previous[0], status="cancelled"), cal_id)

    def move_event(self, src_cal: str, event_id: str, dst_cal: str) -> EventRef:
        self._before("move_event")
        self._require_calendar(src_cal)
        self._require_calendar(dst_cal)
        previous = self._events[src_cal].get(event_id)
        if previous is None or previous[0].status == "cancelled":
            raise GoogleApiError(404, "Event was not found")
        self._version += 1
        event = replace(previous[0], etag=str(int(previous[0].etag or "0") + 1))
        self._events[src_cal][event_id] = (replace(event, status="cancelled"), self._version)
        self._version += 1
        self._events[dst_cal][event_id] = (event, self._version)
        return EventRef(event.id, event.etag)

    def watch_events(
        self,
        cal_id: str,
        *,
        channel_id: str,
        address: str,
        token: str,
        ttl_seconds: int,
    ) -> WatchHandle:
        self._before("watch_events")
        self._require_calendar(cal_id)
        self.watch_requests.append(
            {"calendar_id": cal_id, "channel_id": channel_id, "address": address, "token": token}
        )
        handle = WatchHandle(
            channel_id=channel_id,
            resource_id=f"fake-resource-{channel_id[:8]}",
            expires_at=now() + timedelta(seconds=ttl_seconds),
        )
        self.watches.append(handle)
        return handle

    def stop_channel(self, channel_id: str, resource_id: str) -> None:
        self._before("stop_channel")
        self.stopped_channels.append((channel_id, resource_id))

    def event(self, cal_id: str, event_id: str) -> CalendarEvent | None:
        """Return a stored event to make fake state assertions easy in tests."""
        record = self._events.get(cal_id, {}).get(event_id)
        return record[0] if record is not None else None


# Dev singleton: ids carry a per-process token so a reloaded server never
# minted ids that collide with placements a previous process already stored
# (`placement.google_event_id` is unique).
_fake_calendar_port = FakeCalendarPort(id_prefix=f"fake-{uuid4().hex[:6]}-event")


def get_fake_calendar_port() -> FakeCalendarPort:
    """Return the process-wide fake used in local fake-Google mode."""
    return _fake_calendar_port


def reset_fake_calendar_port(
    calendars: list[CalendarInfo] | None = None,
    *,
    tz: ZoneInfo | None = None,
) -> FakeCalendarPort:
    """Replace the process fake, providing isolation for tests and local seed resets."""
    global _fake_calendar_port
    _fake_calendar_port = FakeCalendarPort(calendars, tz=tz)
    return _fake_calendar_port
