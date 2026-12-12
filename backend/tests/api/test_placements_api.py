"""BE-15 direct user placement actions."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.integrations.google.fake import reset_fake_calendar_port
from scheduler.integrations.google.port import CalendarInfo, EventBody
from scheduler.models import OWNER_ID, Calendar, Placement, Task
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext
from scheduler.services.snapshot import build


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def _calendar_and_task(db_session: Session) -> tuple[Calendar, Task]:
    calendar = Calendar(
        user_id=OWNER_ID,
        google_calendar_id="placements-test",
        summary="Tasks",
        color="#4285F4",
        access_role="owner",
        writable=True,
        enabled=True,
    )
    db_session.add(calendar)
    db_session.flush()
    task = Task(
        user_id=OWNER_ID,
        title="Study",
        est_min=60,
        priority_key="normal",
        split_key="atomic",
        calendar_id=calendar.id,
        min_chunk_min=30,
        created_by="user",
        updated_by="user",
    )
    db_session.add(task)
    db_session.commit()
    return calendar, task


def test_move_pins_block_and_planning_snapshot_keeps_it_fixed(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calendar, task = _calendar_and_task(db_session)
    port = reset_fake_calendar_port(
        [CalendarInfo(calendar.google_calendar_id, "Tasks", None, "owner")],
        tz=ZoneInfo("Asia/Kolkata"),
    )
    monkeypatch.setattr("scheduler.services.placements.get_calendar_port", lambda _session: port)
    placement_id = uuid4()
    start = datetime.fromisoformat("2026-12-14T10:00:00+05:30")
    end = datetime.fromisoformat("2026-12-14T10:30:00+05:30")
    event = port.insert_event(
        calendar.google_calendar_id,
        EventBody(
            summary=task.title,
            description="Scheduled by Tartib",
            start=start,
            end=end,
            tz=ZoneInfo("Asia/Kolkata"),
            group_key=f"task:{task.id}",
            placement_id=str(placement_id),
            block_kind="task_chunk",
        ),
    )
    db_session.add(
        Placement(
            id=placement_id,
            user_id=OWNER_ID,
            ref_type="task",
            ref_id=task.id,
            kind="task_chunk",
            local_date=start.date(),
            start_at=start,
            end_at=end,
            calendar_id=calendar.id,
            google_event_id=event.id,
            gcal_etag=event.etag,
            fingerprint=EventBody.fingerprint_for(start, end),
            owner="engine",
            pinned=False,
            created_by="engine",
            updated_by="engine",
        )
    )
    db_session.commit()

    moved = client.post(
        f"/api/v1/placements/{placement_id}/move",
        json={
            "start": "2026-12-15T21:00:00+05:30",
            "end": "2026-12-15T21:30:00+05:30",
        },
    )

    assert moved.status_code == 200, moved.text
    db_session.expire_all()
    placement = db_session.scalar(select(Placement).where(Placement.id == placement_id))
    assert placement is not None and placement.owner == "user" and placement.pinned
    plan_input, _current = build(db_session, datetime(2026, 12, 15, 12, tzinfo=UTC))
    assert any(block.placement_id == placement.id for block in plan_input.fixed)


def test_user_create_writes_a_pinned_owned_event(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calendar, task = _calendar_and_task(db_session)
    port = reset_fake_calendar_port(
        [CalendarInfo(calendar.google_calendar_id, "Tasks", None, "owner")],
        tz=ZoneInfo("Asia/Kolkata"),
    )
    monkeypatch.setattr("scheduler.services.placements.get_calendar_port", lambda _session: port)

    response = client.post(
        "/api/v1/placements",
        json={
            "task_id": str(task.id),
            "start": "2026-12-14T10:00:00+05:30",
            "end": "2026-12-14T10:30:00+05:30",
        },
    )

    assert response.status_code == 201, response.text
    placement_id = response.json()["block"]["id"]
    db_session.expire_all()
    placement = db_session.scalar(select(Placement).where(Placement.id == placement_id))
    assert placement is not None and placement.pinned and placement.owner == "user"
    event = port.event(calendar.google_calendar_id, placement.google_event_id)
    assert event is not None and event.private["sch_pid"] == str(placement.id)


def test_create_refuses_prayer_overlap(client: TestClient, db_session: Session) -> None:
    _calendar, task = _calendar_and_task(db_session)
    from scheduler.models import PrayerInstance

    prayer = PrayerInstance(
        user_id=OWNER_ID,
        date=datetime(2026, 12, 14).date(),
        name="dhuhr",
        anchor_at=datetime(2026, 12, 14, 7, 30, tzinfo=UTC),
        window_start=datetime(2026, 12, 14, 7, 30, tzinfo=UTC),
        window_end=datetime(2026, 12, 14, 8, 30, tzinfo=UTC),
        duration_min=30,
    )
    db_session.add(prayer)
    db_session.flush()
    db_session.add(
        Placement(
            user_id=OWNER_ID,
            ref_type="prayer",
            ref_id=prayer.id,
            kind="prayer",
            local_date=prayer.date,
            start_at=datetime(2026, 12, 14, 7, 30, tzinfo=UTC),
            end_at=datetime(2026, 12, 14, 8, tzinfo=UTC),
            calendar_id=task.calendar_id,
            created_by="engine",
            updated_by="engine",
        )
    )
    db_session.commit()

    response = client.post(
        "/api/v1/placements",
        json={
            "task_id": str(task.id),
            "start": "2026-12-14T13:00:00+05:30",
            "end": "2026-12-14T13:30:00+05:30",
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "OVERLAPS_PRAYER"
