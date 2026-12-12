"""IN-03 calendar discovery, name resolution and routing flags (SET-2..4)."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import scheduler.services.calendars as calendars_service
from scheduler.integrations.google.port import CalendarInfo
from scheduler.models import OWNER_ID, AuditEntry, Calendar, VocabItem
from scheduler.schemas.calendars import CalendarPatchIn
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings


@pytest.fixture()
def session(db_session: Session) -> Iterator[Session]:
    """Seeded session; the owner and every settings section must exist first."""
    seed(db_session)
    db_session.commit()
    yield db_session


def _port(*calendars: CalendarInfo) -> None:
    """Replace the provider call with a fixed calendar list."""

    def fake_fetch(_session: Session) -> list[CalendarInfo]:
        return list(calendars)

    calendars_service.fetch_calendars = fake_fetch  # type: ignore[assignment]


@pytest.fixture(autouse=True)
def _restore_fetch() -> Iterator[None]:
    original = calendars_service.fetch_calendars
    yield
    calendars_service.fetch_calendars = original  # type: ignore[assignment]


def _info(cal_id: str, summary: str, role: str = "owner") -> CalendarInfo:
    return CalendarInfo(id=cal_id, summary=summary, color="#039be5", access_role=role)


def test_discovery_creates_calendars_unrouted_and_is_idempotent(session: Session) -> None:
    _port(_info("primary", "Tartib"), _info("work", "Work", "reader"))
    actor = ActorContext("user")

    first = calendars_service.discover(actor, session)
    second = calendars_service.discover(actor, session)

    assert (first.calendars, first.created, first.updated) == (2, 2, 0)
    assert (second.calendars, second.created, second.updated) == (2, 0, 0)
    rows = {row.google_calendar_id: row for row in session.scalars(select(Calendar)).all()}
    assert set(rows) == {"primary", "work"}
    assert all(not row.read_meetings and not row.writable for row in rows.values())


def test_discovery_resolves_seeded_names_and_subject_defaults(session: Session) -> None:
    _port(_info("primary", "Prayers"), _info("tasks", "Tasks & Todos"), _info("learn", "Learnings"))
    actor = ActorContext("user")

    result = calendars_service.discover(actor, session)

    prayers = session.scalar(select(Calendar).where(Calendar.summary == "Prayers"))
    habits = session.scalar(select(Calendar).where(Calendar.summary == "Tasks & Todos"))
    learnings = session.scalar(select(Calendar).where(Calendar.summary == "Learnings"))
    assert prayers is not None and habits is not None and learnings is not None
    settings = get_settings(session)
    assert settings.calendars.prayers_calendar_id == prayers.id
    assert settings.calendars.habits_calendar_id == habits.id
    cybersec = session.scalar(
        select(VocabItem).where(VocabItem.kind == "subject", VocabItem.key == "cybersec")
    )
    assert cybersec is not None
    assert cybersec.meta["default_calendar"] == str(learnings.id)
    assert result.resolved["prayers_calendar_id"] == "Prayers"


def test_an_unmatched_name_stays_unresolved(session: Session) -> None:
    _port(_info("primary", "Something Else"))
    actor = ActorContext("user")

    result = calendars_service.discover(actor, session)

    assert get_settings(session).calendars.prayers_calendar_id is None
    assert "prayers_calendar_id" not in result.resolved


def test_a_lost_write_role_clears_writable(session: Session) -> None:
    _port(_info("team", "Team"))
    actor = ActorContext("user")
    calendars_service.discover(actor, session)
    row = session.scalar(select(Calendar).where(Calendar.google_calendar_id == "team"))
    assert row is not None
    calendars_service.patch_calendar(
        actor, session, row.id, CalendarPatchIn(writable=True, read_meetings=True)
    )
    assert row.writable is True

    _port(_info("team", "Team", "reader"))
    calendars_service.discover(actor, session)

    session.refresh(row)
    assert row.writable is False
    assert row.read_meetings is True


def test_patch_refuses_a_write_on_a_read_only_calendar(session: Session) -> None:
    _port(_info("work", "Work", "reader"))
    actor = ActorContext("user")
    calendars_service.discover(actor, session)
    row = session.scalar(select(Calendar).where(Calendar.google_calendar_id == "work"))
    assert row is not None

    with pytest.raises(calendars_service.CalendarValidationError) as raised:
        calendars_service.patch_calendar(actor, session, row.id, CalendarPatchIn(writable=True))

    assert raised.value.code == "CALENDAR_NOT_WRITABLE"
    assert raised.value.status == 422


def test_patch_flags_are_audited_and_a_missing_calendar_is_404(session: Session) -> None:
    _port(_info("work", "Work", "reader"))
    actor = ActorContext("user")
    calendars_service.discover(actor, session)
    row = session.scalar(select(Calendar).where(Calendar.google_calendar_id == "work"))
    assert row is not None

    updated = calendars_service.patch_calendar(
        actor, session, row.id, CalendarPatchIn(label="Job", read_meetings=True)
    )

    assert updated.label == "Job"
    assert updated.read_meetings is True
    audit = session.scalar(
        select(AuditEntry).where(AuditEntry.area == "calendars", AuditEntry.action == "update")
    )
    assert audit is not None
    assert audit.before is not None and audit.after is not None
    assert audit.before["read_meetings"] is False
    assert audit.after["read_meetings"] is True

    with pytest.raises(calendars_service.CalendarValidationError) as raised:
        calendars_service.patch_calendar(
            actor, session, UUID("00000000-0000-0000-0000-000000000001"), CalendarPatchIn()
        )
    assert raised.value.status == 404


def test_routing_table_shows_every_route_and_nulls_while_unrouted(session: Session) -> None:
    actor = ActorContext("user")
    _port(_info("primary", "Prayers"), _info("learn", "Learnings"))
    calendars_service.discover(actor, session)
    prayers = session.scalar(select(Calendar).where(Calendar.summary == "Prayers"))
    assert prayers is not None
    rows = {row.key: row for row in calendars_service.routing_table(session)}

    assert rows["prayers"].calendar_id == prayers.id
    assert rows["prayers"].calendar_name == "Prayers"
    assert rows["qada"].calendar_id == prayers.id  # None falls back to prayers
    assert rows["habits"].calendar_id is None
    assert rows["habits"].calendar_name is None
    assert rows["cybersec"].calendar_name == "Learnings"
    assert rows["arabic"].calendar_id is None


def test_discovery_is_audited(session: Session) -> None:
    _port(_info("primary", "Prayers"))

    calendars_service.discover(ActorContext("user"), session)

    audit = session.scalar(
        select(AuditEntry).where(AuditEntry.area == "calendars", AuditEntry.action == "discover")
    )
    assert audit is not None
    assert audit.after is not None
    assert audit.after["created"] == 1
    assert audit.after["calendars"] == 1
    assert OWNER_ID is not None
