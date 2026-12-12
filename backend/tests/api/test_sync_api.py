"""IN-05 on-demand calendar sync endpoint."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
import scheduler.services.calendar_sync as sync
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.integrations.google.port import CalendarEvent, EventPage
from scheduler.models import OWNER_ID, Calendar, ExternalEvent, Job
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext

START = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


class Port:
    """One page of a single meeting, so the route's wiring is what is under test."""

    def __init__(self) -> None:
        self.calls: list[str | None] = []

    def list_events(self, cal_id, *, sync_token, time_min, time_max):
        self.calls.append(sync_token)
        return EventPage(
            events=(
                CalendarEvent(
                    id="meeting-1",
                    etag="e",
                    summary="Standup",
                    description="",
                    start_at=START,
                    end_at=START + timedelta(minutes=30),
                    all_day=False,
                    transparency="opaque",
                    response_status="accepted",
                    status="confirmed",
                ),
            ),
            next_sync_token="tok-2",
        )


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.add(
        Calendar(
            user_id=OWNER_ID,
            google_calendar_id="work",
            summary="Work",
            color="#039be5",
            access_role="owner",
            read_meetings=True,
        )
    )
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    monkeypatch.setattr(sync, "get_calendar_port", lambda _session: Port())
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def test_sync_reads_the_calendar_and_queues_a_replan(client: TestClient, db_engine) -> None:
    response = client.post("/api/v1/sync/calendar", json={})

    assert response.status_code == 200
    payload = response.json()
    assert (payload["calendars"], payload["events"], payload["changed"]) == (1, 1, 1)
    assert payload["replan_queued"] is True
    with sessionmaker(db_engine)() as session:
        assert session.scalar(
            select(ExternalEvent).where(ExternalEvent.google_event_id == "meeting-1")
        )
        assert session.scalar(select(Job).where(Job.kind == "replan")) is not None


def test_sync_accepts_no_body(client: TestClient) -> None:
    assert client.post("/api/v1/sync/calendar").status_code == 200


def test_sync_reports_an_unknown_calendar(client: TestClient) -> None:
    response = client.post(
        "/api/v1/sync/calendar", json={"calendar_id": "00000000-0000-0000-0000-000000000001"}
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CALENDAR_NOT_FOUND"


def test_sync_is_user_only(client: TestClient) -> None:
    client.app.dependency_overrides[get_actor] = lambda: ActorContext("agent:assistant")

    response = client.post("/api/v1/sync/calendar", json={})

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "FORBIDDEN_SCOPE"
