"""Google Calendar port, real client and fake test implementation."""

from scheduler.integrations.google.factory import get_calendar_port
from scheduler.integrations.google.port import (
    CalendarEvent,
    CalendarInfo,
    CalendarPort,
    EventBody,
    EventPage,
    EventRef,
    GoogleApiError,
)

__all__ = [
    "CalendarEvent",
    "CalendarInfo",
    "CalendarPort",
    "EventBody",
    "EventPage",
    "EventRef",
    "GoogleApiError",
    "get_calendar_port",
]
