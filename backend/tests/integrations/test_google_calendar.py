"""IN-04 CalendarPort, fake semantics and real request mapping."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest
from googleapiclient.errors import HttpError

from scheduler.integrations.google.client import GoogleCalendarClient
from scheduler.integrations.google.fake import FakeCalendarPort
from scheduler.integrations.google.port import (
    CalendarInfo,
    CalendarPort,
    EventBody,
    GoogleApiError,
    event_datetime,
)

TZ = ZoneInfo("Asia/Kolkata")
START = datetime(2026, 12, 12, 18, 30, tzinfo=TZ)


def _body(start: datetime = START, minutes: int = 45) -> EventBody:
    return EventBody(
        summary="Review notes",
        description="Scheduled by Tartib",
        start=start,
        end=start + timedelta(minutes=minutes),
        tz=TZ,
        group_key="task:review",
        placement_id="placement-1",
        block_kind="task_chunk",
    )


def _typed_port(port: CalendarPort) -> CalendarPort:
    """The fake is passed as the structural Protocol used by integrations."""
    return port


def test_event_body_uses_typed_time_and_private_ownership_markers() -> None:
    payload = _body().as_google_json()

    assert payload["start"] == {
        "dateTime": "2026-12-12T18:30:00+05:30",
        "timeZone": "Asia/Kolkata",
    }
    assert payload["reminders"] == {"useDefault": False}
    assert payload["extendedProperties"]["private"] == {
        "sch_app": "1",
        "sch_key": "task:review",
        "sch_pid": "placement-1",
        "sch_kind": "task_chunk",
        "sch_fp": EventBody.fingerprint_for(_body().start, _body().end),
    }


def test_event_datetime_handles_date_time_and_exclusive_all_day_end() -> None:
    timed, timed_all_day = event_datetime({"dateTime": "2026-12-12T18:30:00+05:30"}, TZ)
    all_day, is_all_day = event_datetime({"date": "2026-12-13"}, TZ)
    missing, missing_all_day = event_datetime(None, TZ)

    assert timed == START
    assert timed_all_day is False
    assert all_day == datetime(2026, 12, 13, tzinfo=TZ)
    assert is_all_day is True
    assert missing is None
    assert missing_all_day is False


def test_fake_sync_tokens_writes_move_tombstone_and_delete() -> None:
    fake = FakeCalendarPort(
        [
            CalendarInfo("primary", "Primary", "#4285F4", "owner", True),
            CalendarInfo("work", "Work", "#0B8043", "writer"),
        ],
        tz=TZ,
    )
    port = _typed_port(fake)
    initial = port.list_events("primary", sync_token=None, time_min=None, time_max=None)
    created = port.insert_event("primary", _body())
    incremental = port.list_events(
        "primary", sync_token=initial.next_sync_token, time_min=None, time_max=None
    )
    unchanged = port.list_events(
        "primary", sync_token=incremental.next_sync_token, time_min=None, time_max=None
    )

    assert created.id == "fake-event-1"
    assert [event.id for event in incremental.events] == [created.id]
    assert unchanged.events == ()

    moved = port.move_event("primary", created.id, "work")
    source_delta = port.list_events(
        "primary", sync_token=incremental.next_sync_token, time_min=None, time_max=None
    )
    destination_delta = port.list_events(
        "work", sync_token=initial.next_sync_token, time_min=None, time_max=None
    )
    assert source_delta.events[0].status == "cancelled"
    assert destination_delta.events[0].id == moved.id

    port.delete_event("work", moved.id)
    deleted = port.list_events(
        "work", sync_token=destination_delta.next_sync_token, time_min=None, time_max=None
    )
    assert deleted.events[0].status == "cancelled"
    port.delete_event("work", "already-gone")


def test_fake_failure_injection_and_retryability() -> None:
    fake = FakeCalendarPort([CalendarInfo("primary", "Primary", "#4285F4", "owner", True)])
    fake.fail_next(2, "insert_event")

    for _ in range(2):
        with pytest.raises(GoogleApiError) as raised:
            fake.insert_event("primary", _body())
        assert raised.value.status == 503
        assert raised.value.retryable is True

    assert fake.insert_event("primary", _body()).id == "fake-event-1"
    assert GoogleApiError(404, "missing").retryable is False


def test_default_fake_has_the_development_calendar_set() -> None:
    fake = FakeCalendarPort()
    calendars = fake.list_calendars()

    assert {calendar.summary for calendar in calendars} == {
        "Work",
        "Prayers",
        "Learnings",
        "Family",
        "Fun/Entertainment/Trips",
        "Arabic",
        "Tasks & Todos",
    }
    work = next(calendar for calendar in calendars if calendar.summary == "Work")
    assert work.access_role == "reader"


class _FakeRequest:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls = 0

    def execute(self) -> Any:
        self.calls += 1
        if isinstance(self.response, HttpError):
            raise self.response
        return self.response


class _Events:
    def __init__(self, responses: list[dict[str, Any] | HttpError]) -> None:
        self.responses = responses
        self.params: list[dict[str, object]] = []

    def list(self, **params: object) -> _FakeRequest:
        self.params.append(params)
        return _FakeRequest(self.responses.pop(0))


class _CalendarService:
    def __init__(self, events: _Events) -> None:
        self._events = events

    def events(self) -> _Events:
        return self._events


def test_real_client_expands_recurring_events_and_pages_with_sync_token() -> None:
    event_service = _Events(
        [
            {
                "items": [
                    {
                        "id": "meeting-1",
                        "summary": "Standup",
                        "start": {"dateTime": "2026-12-12T09:00:00+05:30"},
                        "end": {"dateTime": "2026-12-12T09:15:00+05:30"},
                        "attendees": [{"self": True, "responseStatus": "accepted"}],
                    }
                ],
                "nextPageToken": "page-2",
            },
            {
                "items": [
                    {
                        "id": "all-day-1",
                        "summary": "Leave",
                        "start": {"date": "2026-12-13"},
                        "end": {"date": "2026-12-14"},
                    }
                ],
                "nextSyncToken": "sync-1",
            },
        ]
    )
    client = GoogleCalendarClient(
        credentials=object(),
        tz=TZ,
        service=_CalendarService(event_service),
    )

    page = client.list_events(
        "primary",
        sync_token="sync-0",
        time_min=None,
        time_max=None,
    )

    assert event_service.params[0]["singleEvents"] is True
    assert event_service.params[0]["showDeleted"] is True
    assert event_service.params[0]["syncToken"] == "sync-0"
    assert "timeMin" not in event_service.params[0]
    assert event_service.params[1]["pageToken"] == "page-2"
    assert page.next_sync_token == "sync-1"
    assert [(event.id, event.all_day) for event in page.events] == [
        ("meeting-1", False),
        ("all-day-1", True),
    ]
    assert page.events[0].response_status == "accepted"


def test_real_client_retries_rate_limit_and_accepts_empty_delete_response() -> None:
    response = Mock()
    response.status = 429
    rate_limited = HttpError(response, b'{"error":{"message":"Rate limited"}}')
    sleeps: list[float] = []
    request = _FakeRequest(rate_limited)
    request.execute = Mock(side_effect=[rate_limited, {"id": "created", "etag": "e1"}])

    class _WritableEvents(_Events):
        def insert(self, **_params: object) -> _FakeRequest:
            return request

        def delete(self, **_params: object) -> _FakeRequest:
            return _FakeRequest(None)

    event_service = _WritableEvents([])
    client = GoogleCalendarClient(
        credentials=object(),
        tz=TZ,
        service=_CalendarService(event_service),
        sleep=sleeps.append,
    )

    created = client.insert_event("primary", _body())
    client.delete_event("primary", created.id)

    assert created == type(created)("created", "e1")
    assert sleeps == [1.0]
