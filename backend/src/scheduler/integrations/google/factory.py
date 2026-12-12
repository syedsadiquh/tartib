"""Select fake or authenticated Google Calendar implementation."""

from __future__ import annotations

from importlib import import_module
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.config import get_env
from scheduler.integrations.google.client import GoogleCalendarClient
from scheduler.integrations.google.fake import get_fake_calendar_port
from scheduler.integrations.google.port import CalendarInfo, CalendarPort, GoogleApiError
from scheduler.models import OWNER_ID, Calendar
from scheduler.services.settings import get_settings


def get_calendar_port(session: Session) -> CalendarPort:
    """Return the configured port; OAuth credential refresh is owned by IN-02."""
    if get_env().FAKE_GOOGLE:
        port = get_fake_calendar_port()
        calendars = session.scalars(
            select(Calendar).where(Calendar.user_id == OWNER_ID).order_by(Calendar.id)
        ).all()
        for calendar in calendars:
            port.add_calendar(
                CalendarInfo(
                    id=calendar.google_calendar_id,
                    summary=calendar.summary,
                    color=calendar.color,
                    access_role=calendar.access_role,
                )
            )
        return port
    try:
        oauth = import_module("scheduler.integrations.google.oauth")
        get_credentials = oauth.get_credentials
        credentials: Any = get_credentials(session)
    except (ImportError, AttributeError) as exc:
        raise GoogleApiError(
            503,
            "Google OAuth credentials are unavailable; connect Google after IN-02 is installed",
        ) from exc
    settings = get_settings(session)
    return GoogleCalendarClient(credentials, ZoneInfo(settings.general.timezone))
