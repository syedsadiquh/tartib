"""IN-05 inbound sync: meetings, user moves, deletions and stray events."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import scheduler.services.calendar_sync as sync
from scheduler.integrations.google.port import (
    CalendarEvent,
    EventBody,
    EventPage,
    GoogleApiError,
)
from scheduler.models import (
    OWNER_ID,
    Calendar,
    CalendarOrphan,
    EngineLog,
    ExternalEvent,
    Job,
    Placement,
    Task,
)
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext

START = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
END = START + timedelta(minutes=60)


@pytest.fixture()
def session(db_session: Session) -> Session:
    seed(db_session)
    db_session.commit()
    return db_session


@pytest.fixture()
def calendar(session: Session) -> Calendar:
    row = Calendar(
        user_id=OWNER_ID,
        google_calendar_id="work",
        summary="Work",
        color="#039be5",
        access_role="owner",
        read_meetings=True,
    )
    session.add(row)
    session.commit()
    return row


def _meeting(
    event_id: str = "meeting-1", *, response: str | None = None, status: str = "confirmed"
):
    return CalendarEvent(
        id=event_id,
        etag="etag-1",
        summary="Standup",
        description="",
        start_at=START,
        end_at=END,
        all_day=False,
        transparency="opaque",
        response_status=response,
        status=status,
    )


def _owned(
    event_id: str,
    placement_id: UUID,
    *,
    start: datetime = START,
    end: datetime = END,
    fingerprint: str | None = None,
    status: str = "confirmed",
):
    return CalendarEvent(
        id=event_id,
        etag="etag-1",
        summary="Deep work",
        description="",
        start_at=start,
        end_at=end,
        all_day=False,
        transparency="opaque",
        response_status=None,
        status=status,
        private={
            "sch_app": "1",
            "sch_pid": str(placement_id),
            "sch_fp": fingerprint or EventBody.fingerprint_for(start, end),
        },
    )


class StubPort:
    """Deterministic calendar port: one page per calendar, optional GONE once."""

    def __init__(self, events, *, gone_once: bool = False, token: str = "tok-2") -> None:
        self.events = list(events)
        self.gone_once = gone_once
        self.token = token
        self.calls: list[tuple[str, str | None]] = []

    def list_calendars(self):  # pragma: no cover - unused
        return []

    def list_events(self, cal_id, *, sync_token, time_min, time_max):
        self.calls.append((cal_id, sync_token))
        if self.gone_once and sync_token is not None:
            self.gone_once = False
            raise GoogleApiError(410, "sync token expired")
        return EventPage(events=tuple(self.events), next_sync_token=self.token)

    def insert_event(self, cal_id, ev):  # pragma: no cover - unused
        raise AssertionError

    def patch_event(self, cal_id, event_id, ev):  # pragma: no cover - unused
        raise AssertionError

    def delete_event(self, cal_id, event_id):  # pragma: no cover - unused
        raise AssertionError

    def move_event(self, src_cal, event_id, dst_cal):  # pragma: no cover - unused
        raise AssertionError


def _use(monkeypatch: pytest.MonkeyPatch, port: StubPort) -> None:
    monkeypatch.setattr(sync, "get_calendar_port", lambda _session: port)


def _replans(session: Session) -> list[Job]:
    return list(session.scalars(select(Job).where(Job.kind == "replan")).all())


def test_a_new_meeting_is_stored_and_queues_a_replan(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, StubPort([_meeting()]))

    summary = sync.sync_all(ActorContext("engine"), session)

    assert (summary.calendars, summary.events, summary.changed, summary.replan_queued) == (
        1,
        1,
        1,
        True,
    )
    stored = session.scalar(
        select(ExternalEvent).where(ExternalEvent.google_event_id == "meeting-1")
    )
    assert stored is not None
    assert stored.summary == "Standup"
    assert len(_replans(session)) == 1
    session.refresh(calendar)
    assert calendar.sync_token == "tok-2"
    assert calendar.last_synced_at is not None


def test_a_declined_meeting_is_not_an_obstacle(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    session.add(
        ExternalEvent(
            calendar_id=calendar.id,
            google_event_id="meeting-1",
            summary="Standup",
            start_at=START,
            end_at=END,
        )
    )
    session.commit()
    _use(monkeypatch, StubPort([_meeting(response="declined")]))

    summary = sync.sync_all(ActorContext("engine"), session)

    assert summary.changed == 1
    assert session.scalar(select(ExternalEvent)) is None


def test_a_cancelled_meeting_is_dropped(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    session.add(
        ExternalEvent(
            calendar_id=calendar.id,
            google_event_id="meeting-1",
            summary="Standup",
            start_at=START,
            end_at=END,
        )
    )
    session.commit()
    _use(monkeypatch, StubPort([_meeting(status="cancelled")]))

    sync.sync_all(ActorContext("engine"), session)

    assert session.scalar(select(ExternalEvent)) is None


def _placement(session: Session, calendar: Calendar) -> Placement:
    task = Task(
        user_id=OWNER_ID,
        title="Deep work",
        est_min=60,
        subject_key="cybersec",
        split_key="auto",
        created_by="user",
        updated_by="user",
    )
    session.add(task)
    session.flush()
    row = Placement(
        user_id=OWNER_ID,
        ref_type="task",
        ref_id=task.id,
        kind="task_chunk",
        local_date=date(2026, 12, 14),
        start_at=START,
        end_at=END,
        calendar_id=calendar.id,
        google_event_id="evt-1",
        created_by="user",
        updated_by="user",
    )
    session.add(row)
    session.commit()
    return row


def test_a_block_the_owner_moved_becomes_pinned(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    placement = _placement(session, calendar)
    moved_start = START + timedelta(hours=2)
    moved_end = moved_start + timedelta(minutes=60)
    _use(
        monkeypatch,
        StubPort(
            [
                _owned(
                    "evt-1",
                    placement.id,
                    start=moved_start,
                    end=moved_end,
                    fingerprint=EventBody.fingerprint_for(START, END),
                )
            ]
        ),
    )

    summary = sync.sync_all(ActorContext("engine"), session)

    assert summary.changed == 1
    session.refresh(placement)
    assert placement.pinned is True
    assert placement.owner == "user"
    assert placement.start_at == moved_start
    assert placement.end_at == moved_end
    log = session.scalar(select(EngineLog).where(EngineLog.rule == "PINNED_LEFT_ALONE"))
    assert log is not None
    assert log.category == "pin"


def test_an_untouched_block_is_left_alone(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    placement = _placement(session, calendar)
    _use(monkeypatch, StubPort([_owned("evt-1", placement.id)]))

    summary = sync.sync_all(ActorContext("engine"), session)

    assert summary.changed == 0
    session.refresh(placement)
    assert placement.pinned is False
    assert placement.owner == "engine"


def test_a_block_deleted_in_google_is_released(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    placement = _placement(session, calendar)
    _use(monkeypatch, StubPort([_owned("evt-1", placement.id, status="cancelled")]))

    summary = sync.sync_all(ActorContext("engine"), session)

    assert summary.changed == 1
    session.refresh(placement)
    assert placement.status == "removed"


def test_a_stale_sync_token_falls_back_to_a_full_window(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    calendar.sync_token = "stale"
    session.commit()
    port = StubPort([_meeting()], gone_once=True)
    _use(monkeypatch, port)

    sync.sync_all(ActorContext("engine"), session)

    assert port.calls[0] == ("work", "stale")
    assert port.calls[1] == ("work", None)
    assert calendar.sync_token == "tok-2"


def test_a_stray_app_event_is_recorded_not_deleted(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use(monkeypatch, StubPort([_owned("evt-orphan", uuid4())]))

    summary = sync.sync_all(ActorContext("engine"), session)

    assert summary.orphans == 1
    assert summary.changed == 0
    orphan = session.get(CalendarOrphan, "evt-orphan")
    assert orphan is not None
    assert orphan.summary == "Deep work"


def test_a_cancelled_stray_event_clears_its_orphan_row(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    session.add(
        CalendarOrphan(
            google_event_id="evt-orphan",
            user_id=OWNER_ID,
            calendar_id=calendar.id,
            start_at=START,
            end_at=END,
            summary="Deep work",
        )
    )
    session.commit()
    _use(monkeypatch, StubPort([_owned("evt-orphan", uuid4(), status="cancelled")]))

    sync.sync_all(ActorContext("engine"), session)

    assert session.get(CalendarOrphan, "evt-orphan") is None


def test_an_unrelated_calendar_is_not_read(
    session: Session, calendar: Calendar, monkeypatch: pytest.MonkeyPatch
) -> None:
    session.add(
        Calendar(
            user_id=OWNER_ID,
            google_calendar_id="personal",
            summary="Personal",
            color="#000000",
            access_role="owner",
            read_meetings=False,
            writable=False,
            enabled=True,
        )
    )
    session.commit()
    port = StubPort([_meeting()])
    _use(monkeypatch, port)

    summary = sync.sync_all(ActorContext("engine"), session)

    assert summary.calendars == 1
    assert port.calls == [("work", None)]
