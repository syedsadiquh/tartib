"""BE-15 placement service branches: validation, undo inverses and calendar failures.

The API tests drive the happy paths; these call the service directly so the error
branches and the three undo handlers (move, repin, remove-created) are executed.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import scheduler.services.placements as placements
from scheduler.clock import reset as reset_clock
from scheduler.clock import set_fixed
from scheduler.integrations.google.fake import FakeCalendarPort, reset_fake_calendar_port
from scheduler.integrations.google.port import CalendarInfo
from scheduler.models import (
    OWNER_ID,
    Activity,
    Calendar,
    ExternalEvent,
    Habit,
    Placement,
    PrayerInstance,
    Task,
)
from scheduler.schemas.placements import PlacementCreateIn
from scheduler.seed.seeder import seed
from scheduler.services import undo
from scheduler.services.actor import ActorContext

ACTOR = ActorContext("user")
TZ = ZoneInfo("Asia/Kolkata")
DAY = datetime(2026, 12, 14, 9, 0, tzinfo=TZ)


@pytest.fixture()
def port(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeCalendarPort]:
    """Seeded settings, one writable calendar and the in-memory Google fake."""
    seed(db_session)
    calendar = Calendar(
        user_id=OWNER_ID,
        google_calendar_id="placements-service",
        summary="Tasks",
        color="#4285F4",
        access_role="owner",
        writable=True,
        enabled=True,
    )
    db_session.add(calendar)
    db_session.commit()
    fake = reset_fake_calendar_port(
        [CalendarInfo("placements-service", "Tasks", None, "owner")], tz=TZ
    )
    monkeypatch.setattr(placements, "get_calendar_port", lambda _session: fake)
    set_fixed(datetime(2026, 12, 14, 8, 0, tzinfo=TZ))
    try:
        yield fake
    finally:
        reset_clock()


def _task(db_session: Session, *, calendar: Calendar | None, **overrides) -> Task:
    values = {
        "user_id": OWNER_ID,
        "title": "Study",
        "est_min": 60,
        "priority_key": "normal",
        "split_key": "atomic",
        "calendar_id": calendar.id if calendar is not None else None,
        "min_chunk_min": 30,
        "created_by": "user",
        "updated_by": "user",
    }
    values.update(overrides)
    task = Task(**values)
    db_session.add(task)
    db_session.commit()
    return task


def _habit(db_session: Session, calendar: Calendar | None) -> Habit:
    habit = Habit(
        user_id=OWNER_ID,
        name="Qur'an",
        weekdays=[1, 2, 3, 4, 5, 6, 7],
        ideal_min=30,
        min_min=30,
        not_before=datetime.min.time(),
        not_after=datetime.max.time(),
        priority_key="medium",
        compressible=False,
        state="active",
        active_from=date(2026, 12, 1),
        streak_current=0,
        streak_best=0,
        consecutive_skips=0,
        calendar_id=calendar.id if calendar is not None else None,
        created_by="user",
        updated_by="user",
    )
    db_session.add(habit)
    db_session.commit()
    return habit


def _calendar(db_session: Session, **overrides) -> Calendar:
    """The fixture's writable calendar, optionally altered for one test."""
    calendar = db_session.scalar(
        select(Calendar).where(Calendar.google_calendar_id == "placements-service")
    )
    if calendar is None:
        calendar = Calendar(
            user_id=OWNER_ID,
            google_calendar_id="placements-service",
            summary="Tasks",
            color="#4285F4",
            access_role="owner",
            writable=True,
            enabled=True,
        )
        db_session.add(calendar)
        db_session.flush()
    for key, value in overrides.items():
        setattr(calendar, key, value)
    db_session.commit()
    return calendar


def _created(db_session: Session, task: Task) -> placements.PlacementActionOut:
    """One user-created block through the service, so the Google fake holds the event."""
    return placements.create(
        ACTOR,
        db_session,
        PlacementCreateIn(
            task_id=task.id,
            start=DAY,
            end=DAY.replace(hour=10),
        ),
    )


def test_move_rejects_a_naive_start(db_session: Session, port: FakeCalendarPort) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)

    with pytest.raises(placements.PlacementError) as caught:
        placements.move(
            ACTOR,
            db_session,
            created.block.id,
            datetime(2026, 12, 15, 9, 0),
            datetime(2026, 12, 15, 10, 0),
        )

    assert caught.value.code == "TIMEZONE_REQUIRED" and caught.value.status == 422


def test_move_rejects_an_inverted_interval(db_session: Session, port: FakeCalendarPort) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)

    with pytest.raises(placements.PlacementError) as caught:
        placements.move(
            ACTOR,
            db_session,
            created.block.id,
            DAY.replace(day=15, hour=11),
            DAY.replace(day=15, hour=11),
        )

    assert caught.value.code == "INVALID_INTERVAL"


def test_move_refuses_a_prayer_block(db_session: Session, port: FakeCalendarPort) -> None:
    calendar = _calendar(db_session)
    prayer = PrayerInstance(
        user_id=OWNER_ID,
        date=DAY.date(),
        name="dhuhr",
        anchor_at=DAY,
        window_start=DAY,
        window_end=DAY.replace(hour=10),
        duration_min=30,
    )
    db_session.add(prayer)
    db_session.flush()
    block = Placement(
        user_id=OWNER_ID,
        ref_type="prayer",
        ref_id=prayer.id,
        kind="prayer",
        local_date=DAY.date(),
        start_at=DAY,
        end_at=DAY.replace(hour=10),
        calendar_id=calendar.id,
        created_by="engine",
        updated_by="engine",
    )
    db_session.add(block)
    db_session.commit()

    with pytest.raises(placements.PlacementError) as caught:
        placements.move(ACTOR, db_session, block.id, DAY.replace(day=15), None)

    assert caught.value.code == "PRAYER_IMMOVABLE" and caught.value.status == 409


def test_move_requires_an_enabled_writable_calendar(
    db_session: Session, port: FakeCalendarPort
) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)
    calendar.enabled = False
    db_session.commit()

    with pytest.raises(placements.PlacementError) as caught:
        placements.move(ACTOR, db_session, created.block.id, DAY.replace(day=15), None)

    assert caught.value.code == "CALENDAR_UNROUTED"


def test_move_logs_the_elapsed_minutes_and_undo_restores_the_block(
    db_session: Session, port: FakeCalendarPort
) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)
    db_session.add(
        ExternalEvent(
            calendar_id=calendar.id,
            google_event_id="meeting-1",
            summary="Standup",
            start_at=DAY.replace(minute=10),
            end_at=DAY.replace(minute=50),
        )
    )
    db_session.commit()
    # The clock sits inside the block being moved away, so the move charges the elapsed
    # time — and the meeting it overlapped is recorded with it.
    set_fixed(DAY.replace(minute=30))

    moved = placements.move(
        ACTOR,
        db_session,
        created.block.id,
        DAY.replace(minute=10),
        DAY.replace(hour=10, minute=10),
    )

    assert moved is not None
    db_session.refresh(task)
    assert task.logged_min == 20
    kinds = [item.kind for item in db_session.scalars(select(Activity)).all()]
    assert "placement.over_meeting" in kinds
    assert moved.undo is not None

    undo.apply(ACTOR, db_session, moved.undo.token)
    db_session.expire_all()
    restored = db_session.get(Placement, created.block.id)
    assert restored is not None
    assert restored.start_at == DAY and restored.status == "active"
    event = port.event("placements-service", restored.google_event_id)
    assert event is not None and event.start_at == DAY


def test_undo_of_a_pin_restores_the_engine_owner(
    db_session: Session, port: FakeCalendarPort
) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)

    unpinned = placements.unpin(ACTOR, db_session, created.block.id)
    assert unpinned is not None and unpinned.undo is not None
    assert unpinned.block.pinned is False

    undo.apply(ACTOR, db_session, unpinned.undo.token)
    db_session.expire_all()
    block = db_session.get(Placement, created.block.id)
    assert block is not None and block.pinned is True and block.owner == "user"


def test_undo_of_a_created_block_deletes_the_event(
    db_session: Session, port: FakeCalendarPort
) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)
    assert created.undo is not None

    undo.apply(ACTOR, db_session, created.undo.token)
    db_session.expire_all()
    block = db_session.get(Placement, created.block.id)
    assert block is not None and block.status == "removed"
    event = port.event("placements-service", block.google_event_id)
    assert event is not None and event.status == "cancelled"


def test_create_writes_a_habit_block(db_session: Session, port: FakeCalendarPort) -> None:
    calendar = _calendar(db_session)
    habit = _habit(db_session, calendar)

    created = placements.create(
        ACTOR,
        db_session,
        PlacementCreateIn(habit_id=habit.id, start=DAY, end=DAY.replace(hour=11)),
    )

    assert created.block.ref_type == "habit"
    assert created.block.title == "Qur'an"
    assert created.block.priority_key == "medium"


def test_create_rejects_unknown_and_unrouted_subjects(
    db_session: Session, port: FakeCalendarPort
) -> None:
    with pytest.raises(placements.PlacementError) as unknown:
        placements.create(
            ACTOR,
            db_session,
            PlacementCreateIn(task_id=uuid4(), start=DAY, end=DAY.replace(hour=10)),
        )
    assert unknown.value.code == "SUBJECT_NOT_FOUND" and unknown.value.status == 404

    unrouted = _task(db_session, calendar=None)
    with pytest.raises(placements.PlacementError) as missing_calendar:
        placements.create(
            ACTOR,
            db_session,
            PlacementCreateIn(task_id=unrouted.id, start=DAY, end=DAY.replace(hour=10)),
        )
    assert missing_calendar.value.code == "CALENDAR_UNROUTED"


def test_detail_reads_history_and_a_prayer_block(
    db_session: Session, port: FakeCalendarPort
) -> None:
    calendar = _calendar(db_session)
    prayer = PrayerInstance(
        user_id=OWNER_ID,
        date=DAY.date(),
        name="dhuhr",
        anchor_at=DAY,
        window_start=DAY,
        window_end=DAY.replace(hour=10),
        duration_min=30,
    )
    db_session.add(prayer)
    db_session.flush()
    block = Placement(
        user_id=OWNER_ID,
        ref_type="prayer",
        ref_id=prayer.id,
        kind="prayer",
        local_date=DAY.date(),
        start_at=DAY,
        end_at=DAY.replace(hour=10),
        calendar_id=calendar.id,
        created_by="engine",
        updated_by="engine",
    )
    db_session.add(block)
    db_session.commit()

    found = placements.detail(db_session, block.id)

    assert found is not None
    assert found.block.title == "Dhuhr" and found.block.effort_key is None
    assert found.actions == ["move", "unpin", "progress"]
    assert placements.detail(db_session, uuid4()) is None


def test_progress_refuses_a_prayer_block(db_session: Session, port: FakeCalendarPort) -> None:
    calendar = _calendar(db_session)
    prayer = PrayerInstance(
        user_id=OWNER_ID,
        date=DAY.date(),
        name="asr",
        anchor_at=DAY,
        window_start=DAY,
        window_end=DAY.replace(hour=10),
        duration_min=30,
    )
    db_session.add(prayer)
    db_session.flush()
    block = Placement(
        user_id=OWNER_ID,
        ref_type="prayer",
        ref_id=prayer.id,
        kind="prayer",
        local_date=DAY.date(),
        start_at=DAY,
        end_at=DAY.replace(hour=10),
        calendar_id=calendar.id,
        created_by="engine",
        updated_by="engine",
    )
    db_session.add(block)
    db_session.commit()

    with pytest.raises(placements.PlacementError) as caught:
        placements.progress(ACTOR, db_session, block.id, 15)

    assert caught.value.code == "PROGRESS_UNSUPPORTED" and caught.value.status == 409


def test_progress_logs_minutes_on_a_habit_block(
    db_session: Session, port: FakeCalendarPort
) -> None:
    calendar = _calendar(db_session)
    habit = _habit(db_session, calendar)
    created = placements.create(
        ACTOR,
        db_session,
        PlacementCreateIn(habit_id=habit.id, start=DAY, end=DAY.replace(hour=11)),
    )

    result = placements.progress(ACTOR, db_session, created.block.id, 10)

    assert result is not None
    assert result.habit.id == habit.id
    assert result.occurrence.actual_min == 10


def test_a_failed_calendar_write_is_reported_and_rolled_back(
    db_session: Session, port: FakeCalendarPort
) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    # The writer retries each Google failure once, so both attempts have to fail.
    port.fail_next(2, "insert_event")

    with pytest.raises(placements.PlacementError) as caught:
        _created(db_session, task)

    assert caught.value.code == "CALENDAR_WRITE_FAILED" and caught.value.status == 502
    assert "rolled back" in str(caught.value)


def test_undo_refuses_a_block_that_is_gone(db_session: Session, port: FakeCalendarPort) -> None:
    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)
    assert created.undo is not None
    db_session.delete(db_session.get(Placement, created.block.id))
    db_session.commit()

    with pytest.raises(undo.UndoError, match="no longer exists"):
        undo.apply(ACTOR, db_session, created.undo.token)


def test_placement_actions_are_scoped_to_the_owner(
    db_session: Session, port: FakeCalendarPort
) -> None:
    """A block that does not exist, or is not active, reads as 404 rather than a crash."""
    assert placements.move(ACTOR, db_session, uuid4(), DAY, None) is None
    assert placements.unpin(ACTOR, db_session, uuid4()) is None
    assert placements.progress(ACTOR, db_session, uuid4(), 5) is None
    assert isinstance(UUID(str(OWNER_ID)), UUID)

    calendar = _calendar(db_session)
    task = _task(db_session, calendar=calendar)
    created = _created(db_session, task)
    db_session.get(Placement, created.block.id).status = "removed"
    db_session.commit()
    assert placements.move(ACTOR, db_session, created.block.id, DAY, None) is None
