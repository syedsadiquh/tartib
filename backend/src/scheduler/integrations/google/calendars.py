"""List the calendars on the connected Google account (IN-03, SET-2).

The port already normalizes Google's page payloads; this module is the single place
discovery talks to Google, so the service never imports a client directly.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from scheduler.integrations.google.factory import get_calendar_port
from scheduler.integrations.google.port import CalendarInfo


def fetch_calendars(session: Session) -> list[CalendarInfo]:
    """Return every calendar the connected account can see, ordered by provider id."""
    port = get_calendar_port(session)
    return sorted(port.list_calendars(), key=lambda info: info.id)
