"""IN-15 push-channel lifecycle: open, renew, fall back and stop (D-29, CAL-4)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import scheduler.services.calendar_watch as watch_service
from scheduler.clock import now
from scheduler.constants import GOOGLE_WATCH_TTL_SEC
from scheduler.integrations.google.fake import FakeCalendarPort
from scheduler.integrations.google.port import CalendarInfo, GoogleApiError
from scheduler.models import OWNER_ID, Calendar, CalendarWatch
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext

ACTOR = ActorContext("engine", auto_approved=True)


class RefusingPort(FakeCalendarPort):
    """A provider that rejects the webhook address the way Google does on a bad host."""

    def watch_events(self, cal_id, *, channel_id, address, token, ttl_seconds):
        raise GoogleApiError(400, "Notifications are not supported at this address")


@pytest.fixture()
def session(db_session: Session) -> Iterator[Session]:
    seed(db_session)
    db_session.commit()
    yield db_session


@pytest.fixture()
def calendar(session: Session) -> Calendar:
    row = Calendar(
        user_id=OWNER_ID,
        google_calendar_id="primary",
        summary="Tartib",
        color="#039be5",
        access_role="owner",
        read_meetings=True,
        writable=True,
    )
    session.add(row)
    session.commit()
    return row


@pytest.fixture()
def port(monkeypatch: pytest.MonkeyPatch) -> FakeCalendarPort:
    fake = FakeCalendarPort([CalendarInfo("primary", "Tartib", "#039be5", "owner")])
    monkeypatch.setattr(watch_service, "get_calendar_port", lambda _session: fake)
    return fake


def _watches(session: Session) -> list[CalendarWatch]:
    return list(session.scalars(select(CalendarWatch)).all())


def test_ensure_watches_opens_one_channel_per_calendar(
    session: Session, calendar: Calendar, port: FakeCalendarPort
) -> None:
    summary = watch_service.ensure_watches(ACTOR, session)

    assert (summary.calendars, summary.opened, summary.renewed, summary.failed) == (1, 1, 0, 0)
    (watch,) = _watches(session)
    assert watch.calendar_id == calendar.id
    assert watch.stopped_at is None
    assert watch.resource_id.startswith("fake-resource-")
    # Seven days, the provider's maximum, and the address Google must call back.
    lifetime = (watch.expires_at - now()).total_seconds()
    assert GOOGLE_WATCH_TTL_SEC - 5 <= lifetime <= GOOGLE_WATCH_TTL_SEC
    (request,) = port.watch_requests
    assert request["address"] == "http://localhost:8000/api/v1/google/webhook"
    # The token goes to Google and never into the database.
    assert request["token"]
    assert watch.token_hash != request["token"].encode()


def test_a_healthy_channel_is_not_reopened(
    session: Session, calendar: Calendar, port: FakeCalendarPort
) -> None:
    watch_service.ensure_watches(ACTOR, session)
    session.commit()

    second = watch_service.ensure_watches(ACTOR, session)

    assert (second.opened, second.renewed, second.failed) == (0, 0, 0)
    assert len(port.watch_requests) == 1
    assert len(_watches(session)) == 1


def test_a_channel_near_expiry_is_renewed_and_the_old_one_stopped(
    session: Session, calendar: Calendar, port: FakeCalendarPort
) -> None:
    watch_service.ensure_watches(ACTOR, session)
    session.commit()
    (old,) = _watches(session)
    old.expires_at = now() + timedelta(hours=1)
    session.commit()

    summary = watch_service.ensure_watches(ACTOR, session)

    assert (summary.opened, summary.renewed) == (0, 1)
    rows = _watches(session)
    assert len(rows) == 2
    assert old.stopped_at is not None
    assert port.stopped_channels == [(old.channel_id, old.resource_id)]
    fresh = next(row for row in rows if row is not old)
    assert fresh.expires_at > now()


def test_a_refused_address_falls_back_to_minute_polling(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(watch_service, "get_calendar_port", lambda _session: RefusingPort())

    summary = watch_service.ensure_watches(ACTOR, session)

    assert summary.failed == 1
    assert _watches(session) == []
    assert watch_service.watches_are_healthy(session) is False
    assert watch_service.sync_interval_minutes(session) == 1


def test_stop_all_closes_every_open_channel(
    session: Session, calendar: Calendar, port: FakeCalendarPort
) -> None:
    watch_service.ensure_watches(ACTOR, session)

    stopped = watch_service.stop_all(ACTOR, session)

    assert stopped == 1
    (watch,) = _watches(session)
    assert watch.stopped_at is not None
    assert port.stopped_channels == [(watch.channel_id, watch.resource_id)]
    assert watch_service.calendar_for_notification(session, watch.channel_id, "any") is None


def test_a_notification_needs_a_live_channel_and_its_own_token(
    session: Session, calendar: Calendar, port: FakeCalendarPort
) -> None:
    watch_service.ensure_watches(ACTOR, session)
    session.commit()
    channel_id = port.watch_requests[0]["channel_id"]
    token = port.watch_requests[0]["token"]

    assert watch_service.calendar_for_notification(session, channel_id, token) is not None
    assert watch_service.calendar_for_notification(session, channel_id, "wrong") is None
    assert watch_service.calendar_for_notification(session, channel_id, None) is None
    assert watch_service.calendar_for_notification(session, "no-such-channel", token) is None
