"""BE-25 onboarding: the four steps and the habit suggestions read from real series."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
import scheduler.services.onboarding as onboarding_service
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now
from scheduler.integrations.google.port import CalendarEvent, EventPage
from scheduler.models import OWNER_ID, Calendar
from scheduler.seed.defaults import DEFAULT_TIMEZONE
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings

TZ = ZoneInfo(DEFAULT_TIMEZONE)


class StubPort:
    """A provider that returns one fixed page per calendar."""

    def __init__(self, events: list[CalendarEvent]) -> None:
        self.events = events
        self.calls: list[tuple[str, datetime | None, datetime | None]] = []

    def list_events(self, cal_id: str, *, sync_token, time_min, time_max) -> EventPage:
        self.calls.append((cal_id, time_min, time_max))
        return EventPage(events=tuple(self.events), next_sync_token=None)


def _event(
    *,
    event_id: str,
    summary: str,
    day_offset: int,
    hour: int,
    duration_min: int,
    series: str | None = None,
    all_day: bool = False,
    status: str = "confirmed",
) -> CalendarEvent:
    day = now().astimezone(TZ).date() + timedelta(days=day_offset)
    start = datetime.combine(day, time(hour), tzinfo=TZ)
    return CalendarEvent(
        id=event_id,
        etag="e",
        summary=summary,
        description="",
        start_at=start,
        end_at=start + timedelta(minutes=duration_min),
        all_day=all_day,
        transparency="opaque",
        response_status="accepted",
        status=status,
        recurring_event_id=series,
    )


def _gym_series() -> list[CalendarEvent]:
    """Mon–Sat 06:00–09:00, as six expanded instances of one series.

    Anchored to this week's Monday, not to tomorrow: offsets 1–6 from today
    are Mon–Sat only when today is Sunday, and Tue–Sun the rest of the week.
    The stub port ignores the service's window, so a Monday already past is
    fine here.
    """
    today = now().astimezone(TZ).date()
    monday_offset = -(today.isoweekday() - 1)
    return [
        _event(
            event_id=f"gym-{offset}",
            summary="Gym",
            day_offset=monday_offset + offset,
            hour=6,
            duration_min=180,
            series="series-gym",
        )
        for offset in range(6)
    ]


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.add(
        Calendar(
            user_id=OWNER_ID,
            google_calendar_id="fitness-calendar",
            summary="Gym",
            color="#039be5",
            access_role="owner",
            read_meetings=True,
            writable=True,
        )
    )
    db_session.add(
        Calendar(
            user_id=OWNER_ID,
            google_calendar_id="ignored-calendar",
            summary="Someone else's",
            color="#888888",
            access_role="reader",
            read_meetings=False,
            writable=False,
        )
    )
    db_session.commit()
    monkeypatch.setattr(
        onboarding_service, "get_calendar_port", lambda _session: StubPort(_gym_series())
    )
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def test_state_starts_empty_and_done_is_false(client: TestClient) -> None:
    body = client.get("/api/v1/onboarding/state").json()

    assert body["steps"] == {
        "google": False,
        "location": False,
        "office_hours": False,
        "calendars_habits": False,
    }
    assert body["done"] is False


def test_each_step_flips_its_own_flag_and_the_last_completes_first_run(client: TestClient) -> None:
    step = client.post("/api/v1/onboarding/step", json={"step": "google", "done": True})
    assert step.status_code == 200, step.text
    assert step.json()["steps"]["google"] is True
    assert step.json()["done"] is False

    for name in ("location", "office_hours", "calendars_habits"):
        client.post("/api/v1/onboarding/step", json={"step": name, "done": True})

    final = client.get("/api/v1/onboarding/state").json()
    assert final["done"] is True


def test_a_step_can_be_reopened(client: TestClient) -> None:
    client.post("/api/v1/onboarding/step", json={"step": "location", "done": True})

    reopened = client.post("/api/v1/onboarding/step", json={"step": "location", "done": False})

    assert reopened.json()["steps"]["location"] is False


def test_an_unknown_step_is_rejected(client: TestClient) -> None:
    response = client.post("/api/v1/onboarding/step", json={"step": "taxes", "done": True})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_a_recurring_series_becomes_one_habit_suggestion(
    client: TestClient, db_session: Session
) -> None:
    body = client.get("/api/v1/onboarding/habit-suggestions").json()

    (suggestion,) = body["suggestions"]
    assert suggestion["name"] == "Gym"
    assert suggestion["weekdays"] == [1, 2, 3, 4, 5, 6]
    assert suggestion["ideal_min"] == 180
    assert suggestion["min_min"] == min(get_settings(db_session).habit_defaults.min_min, 180)
    assert suggestion["not_before"] == "05:30:00"
    assert suggestion["not_after"] == "09:30:00"
    assert suggestion["ideal_time"] == "06:00:00"
    assert body["window_days"] == get_settings(db_session).block_rules.planning_window_days


def test_only_calendars_the_app_reads_are_scanned(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class StrictPort(StubPort):
        def list_events(self, cal_id: str, *, sync_token, time_min, time_max) -> EventPage:
            assert cal_id == "fitness-calendar", cal_id
            return super().list_events(
                cal_id, sync_token=sync_token, time_min=time_min, time_max=time_max
            )

    monkeypatch.setattr(
        onboarding_service, "get_calendar_port", lambda _session: StrictPort(_gym_series())
    )

    body = client.get("/api/v1/onboarding/habit-suggestions").json()

    assert [item["name"] for item in body["suggestions"]] == ["Gym"]


def test_one_off_and_all_day_events_are_ignored(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = [
        _event(event_id="one-off", summary="Dentist", day_offset=1, hour=9, duration_min=60),
        _event(
            event_id="all-day",
            summary="Trip",
            day_offset=2,
            hour=0,
            duration_min=1440,
            series="series-trip",
            all_day=True,
        ),
        _event(
            event_id="cancelled",
            summary="Gym",
            day_offset=3,
            hour=6,
            duration_min=180,
            series="series-gym",
            status="cancelled",
        ),
    ]
    monkeypatch.setattr(onboarding_service, "get_calendar_port", lambda _session: StubPort(events))

    body = client.get("/api/v1/onboarding/habit-suggestions").json()

    assert body["suggestions"] == []
