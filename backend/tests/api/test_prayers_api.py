"""BE-12 prayer day reads, Jummah substitution and user prayer actions."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now
from scheduler.engine.timeutil import ceil_to_grid
from scheduler.integrations.google.fake import FakeCalendarPort
from scheduler.integrations.google.port import CalendarInfo, EventBody
from scheduler.models import OWNER_ID, Calendar, Job, Placement, PrayerInstance
from scheduler.seed.defaults import DEFAULT_TIMEZONE
from scheduler.seed.seeder import seed
from scheduler.services import prayers as prayer_service
from scheduler.services.actor import ActorContext

TZ = ZoneInfo(DEFAULT_TIMEZONE)


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def calendar_id(db_engine) -> UUID:
    with sessionmaker(db_engine)() as session:
        row = Calendar(
            user_id=OWNER_ID,
            google_calendar_id="prayers-test",
            summary="Prayers",
            color="#1d76db",
            access_role="owner",
            writable=True,
        )
        session.add(row)
        session.commit()
        return row.id


def test_friday_uses_jummah_instead_of_dhuhr_and_flags_missing_location(
    client: TestClient,
) -> None:
    friday = date(2026, 12, 11)
    response = client.get("/api/v1/prayers", params={"date": friday.isoformat()})

    assert response.status_code == 200, response.text
    body = response.json()
    names = {prayer["name"] for prayer in body["prayers"]}
    assert "jummah" in names
    assert "dhuhr" not in names
    assert "maghrib" not in names
    assert body["flags"] == ["PRAYER_LOCATION_MISSING"]


def test_week_returns_seven_days(client: TestClient) -> None:
    start = date(2026, 12, 7)
    response = client.get("/api/v1/prayers/week", params={"from": start.isoformat()})

    assert response.status_code == 200, response.text
    days = response.json()["days"]
    assert len(days) == 7
    assert [item["date"] for item in days] == [
        (start + timedelta(days=offset)).isoformat() for offset in range(7)
    ]


def test_mark_prayed_truncates_block_and_undo_restores_it(
    client: TestClient,
    db_engine,
    calendar_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    today = now().astimezone(TZ).date()
    response = client.get("/api/v1/prayers", params={"date": today.isoformat()})
    assert response.status_code == 200, response.text
    fajr = next(item for item in response.json()["prayers"] if item["name"] == "fajr")
    prayer_id = UUID(fajr["id"])
    started = now() - timedelta(minutes=15)
    ended = now() + timedelta(minutes=45)
    fake = FakeCalendarPort(
        [CalendarInfo("prayers-test", "Prayers", "#1d76db", "owner")],
        tz=ZoneInfo("Asia/Kolkata"),
    )
    monkeypatch.setattr(prayer_service, "get_calendar_port", lambda _session: fake)
    event = fake.insert_event(
        "prayers-test",
        EventBody(
            summary="Fajr",
            description="Scheduled by Tartib",
            start=started,
            end=ended,
            tz=ZoneInfo("Asia/Kolkata"),
            group_key=f"prayer:{today.isoformat()}:fajr",
            placement_id=str(prayer_id),
            block_kind="prayer",
        ),
    )
    with sessionmaker(db_engine)() as session:
        session.add(
            Placement(
                user_id=OWNER_ID,
                ref_type="prayer",
                ref_id=prayer_id,
                kind="prayer",
                local_date=today,
                start_at=started,
                end_at=ended,
                calendar_id=calendar_id,
                google_event_id=event.id,
                owner="engine",
                pinned=False,
                status="active",
                created_by="engine",
                updated_by="engine",
            )
        )
        session.commit()

    at = now()
    marked = client.post(f"/api/v1/prayers/{prayer_id}/prayed", json={"at": at.isoformat()})
    assert marked.status_code == 200, marked.text
    body = marked.json()
    assert body["prayer"]["state"] == "prayed"
    expected_end = ceil_to_grid(at, 5, at.tzinfo)
    assert datetime.fromisoformat(body["prayer"]["block"]["end"]) == expected_end
    assert body["undo"]["token"]
    assert fake.event("prayers-test", event.id).end_at == expected_end

    undone = client.post(f"/api/v1/undo/{body['undo']['token']}")
    assert undone.status_code == 200, undone.text
    with sessionmaker(db_engine)() as session:
        prayer = session.get(PrayerInstance, prayer_id)
        placement = session.scalar(
            select(Placement).where(Placement.ref_id == prayer_id, Placement.ref_type == "prayer")
        )
        assert prayer is not None and prayer.state == "normal"
        assert placement is not None and placement.status == "active"
        assert placement.end_at == ended
        assert session.scalar(select(Job).where(Job.kind == "replan")) is not None
    assert fake.event("prayers-test", event.id).end_at == ended


def test_calendar_write_failure_leaves_prayer_and_placement_unchanged(
    client: TestClient,
    db_engine,
    calendar_id: UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    today = now().astimezone(TZ).date()
    response = client.get("/api/v1/prayers", params={"date": today.isoformat()})
    fajr = next(item for item in response.json()["prayers"] if item["name"] == "fajr")
    prayer_id = UUID(fajr["id"])
    started = now() - timedelta(minutes=15)
    ended = now() + timedelta(minutes=45)
    fake = FakeCalendarPort(
        [CalendarInfo("prayers-test", "Prayers", "#1d76db", "owner")],
        tz=ZoneInfo("Asia/Kolkata"),
    )
    event = fake.insert_event(
        "prayers-test",
        EventBody(
            summary="Fajr",
            description="Scheduled by Tartib",
            start=started,
            end=ended,
            tz=ZoneInfo("Asia/Kolkata"),
            group_key=f"prayer:{today.isoformat()}:fajr",
            placement_id=str(prayer_id),
            block_kind="prayer",
        ),
    )
    monkeypatch.setattr(prayer_service, "get_calendar_port", lambda _session: fake)
    with sessionmaker(db_engine)() as session:
        session.add(
            Placement(
                user_id=OWNER_ID,
                ref_type="prayer",
                ref_id=prayer_id,
                kind="prayer",
                local_date=today,
                start_at=started,
                end_at=ended,
                calendar_id=calendar_id,
                google_event_id=event.id,
                owner="engine",
                pinned=False,
                status="active",
                created_by="engine",
                updated_by="engine",
            )
        )
        session.commit()
    fake.fail_next(2, "patch_event")

    failed = client.post(f"/api/v1/prayers/{prayer_id}/prayed", json={"at": now().isoformat()})

    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "CALENDAR_WRITE_FAILED"
    with sessionmaker(db_engine)() as session:
        prayer = session.get(PrayerInstance, prayer_id)
        placement = session.scalar(select(Placement).where(Placement.ref_id == prayer_id))
        assert prayer is not None and prayer.state == "normal"
        assert placement is not None and placement.status == "active"
        assert placement.end_at == ended
    assert fake.event("prayers-test", event.id).end_at == ended


def test_move_qada_earlier_marks_prayed_and_undo_restores_pin(
    client: TestClient, db_engine, calendar_id: UUID
) -> None:
    instant = now()
    local_zone = ZoneInfo("Asia/Kolkata")
    local_day = instant.astimezone(local_zone).date()
    old_start = instant + timedelta(hours=2)
    old_end = old_start + timedelta(minutes=45)
    new_start = instant - timedelta(minutes=15)
    with sessionmaker(db_engine)() as session:
        prayer = PrayerInstance(
            user_id=OWNER_ID,
            date=local_day,
            name="isha",
            anchor_at=old_start,
            window_start=old_start,
            window_end=old_end,
            duration_min=45,
            state="qada",
            qada_index=1,
        )
        session.add(prayer)
        session.flush()
        prayer_id = prayer.id
        session.add(
            Placement(
                user_id=OWNER_ID,
                ref_type="prayer",
                ref_id=prayer_id,
                kind="qada",
                local_date=local_day,
                start_at=old_start,
                end_at=old_end,
                calendar_id=calendar_id,
                owner="engine",
                pinned=False,
                status="active",
                created_by="engine",
                updated_by="engine",
            )
        )
        session.commit()

    moved = client.post(f"/api/v1/prayers/{prayer_id}/move", json={"start": new_start.isoformat()})
    assert moved.status_code == 200, moved.text
    body = moved.json()
    assert body["prayer"]["state"] == "prayed"
    assert body["prayer"]["block"]["start"] == new_start.isoformat().replace("+00:00", "Z")
    with sessionmaker(db_engine)() as session:
        placement = session.scalar(select(Placement).where(Placement.ref_id == prayer_id))
        assert placement is not None and placement.owner == "user" and placement.pinned

    undone = client.post(f"/api/v1/undo/{body['undo']['token']}")
    assert undone.status_code == 200, undone.text
    with sessionmaker(db_engine)() as session:
        prayer = session.get(PrayerInstance, prayer_id)
        placement = session.scalar(select(Placement).where(Placement.ref_id == prayer_id))
        assert prayer is not None and prayer.state == "qada"
        assert placement is not None
        assert placement.start_at == old_start
        assert placement.local_date == local_day
        assert placement.owner == "engine" and not placement.pinned
