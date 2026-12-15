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
from scheduler.integrations.google.port import (
    CalendarInfo,
    CalendarPort,
    EventBody,
    GoogleApiError,
)
from scheduler.models import OWNER_ID, Calendar, Placement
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
        # The fake lives in memory, so a server reload empties it while the
        # database keeps placements whose google_event_id it handed out. Adopt
        # those rows back into the fake so moving or deleting them still works
        # in local fake-Google mode.
        by_calendar = {c.id: c.google_calendar_id for c in calendars}
        placements = session.scalars(
            select(Placement).where(
                Placement.user_id == OWNER_ID,
                Placement.status == "active",
                Placement.google_event_id.is_not(None),
            )
        ).all()
        tz = ZoneInfo(get_settings(session).general.timezone)
        for placement in placements:
            cal_id = by_calendar.get(placement.calendar_id)
            if cal_id is None or placement.google_event_id is None:
                continue
            port.adopt_event(
                cal_id,
                placement.google_event_id,
                EventBody(
                    summary="(adopted after reload)",
                    description="",
                    start=placement.start_at,
                    end=placement.end_at,
                    tz=tz,
                    group_key=f"user:{placement.ref_type}:{placement.ref_id}",
                    placement_id=str(placement.id),
                    block_kind=placement.kind,
                ),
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
