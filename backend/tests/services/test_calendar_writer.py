"""IN-06 journaled calendar changes, retry and reverse-order rollback."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from scheduler.integrations.google.fake import FakeCalendarPort
from scheduler.integrations.google.port import CalendarInfo, EventBody, GoogleApiError
from scheduler.services import calendar_writer
from scheduler.services.calendar_writer import ApplyFailed, Op

TZ = ZoneInfo("Asia/Kolkata")
START = datetime(2026, 12, 12, 18, 30, tzinfo=TZ)


def _body(number: int, *, title: str | None = None, offset_min: int = 0) -> EventBody:
    start = START + timedelta(minutes=offset_min)
    return EventBody(
        summary=title or f"Block {number}",
        description="Scheduled by Tartib",
        start=start,
        end=start + timedelta(minutes=30),
        tz=TZ,
        group_key=f"task:{number}",
        placement_id=str(UUID(int=number)),
        block_kind="task_chunk",
    )


def _port() -> FakeCalendarPort:
    return FakeCalendarPort(
        [
            CalendarInfo("primary", "Primary", "#4285F4", "owner"),
            CalendarInfo("work", "Work", "#0B8043", "owner"),
        ],
        tz=TZ,
    )


def _snapshot(port: FakeCalendarPort) -> set[tuple[str, str, str, datetime, datetime]]:
    result: set[tuple[str, str, str, datetime, datetime]] = set()
    for calendar_id in ("primary", "work"):
        events = port.list_events(
            calendar_id,
            sync_token=None,
            time_min=None,
            time_max=None,
        ).events
        result.update(
            (
                calendar_id,
                event.private.get("sch_pid", ""),
                event.summary,
                event.start_at,
                event.end_at,
            )
            for event in events
            if event.status != "cancelled" and event.start_at and event.end_at
        )
    return result


def test_execute_then_rollback_restores_every_kind_and_reports_recreated_ids() -> None:
    port = _port()
    old_patch = port.insert_event("primary", _body(2, title="Before patch"))
    old_delete = port.insert_event("primary", _body(3, title="Before delete", offset_min=60))
    old_move = port.insert_event("primary", _body(4, title="Before move", offset_min=120))
    before_state = _snapshot(port)
    placement_delete = UUID(int=3)
    ops = [
        Op("insert", UUID(int=1), "primary", body=_body(1, title="New")),
        Op(
            "patch",
            UUID(int=2),
            "primary",
            event_id=old_patch.id,
            body=_body(2, title="After patch", offset_min=15),
            before=_body(2, title="Before patch"),
        ),
        Op(
            "delete",
            placement_delete,
            "primary",
            event_id=old_delete.id,
            before=_body(3, title="Before delete", offset_min=60),
        ),
        Op(
            "move",
            UUID(int=4),
            "primary",
            event_id=old_move.id,
            destination_calendar_id="work",
        ),
    ]

    journal = calendar_writer.execute(ops, port)
    assert len(journal.entries) == len(ops)

    result = calendar_writer.rollback(journal, port)

    assert result.errors == ()
    assert result.restored_event_ids[placement_delete] != old_delete.id
    assert _snapshot(port) == before_state


@pytest.mark.parametrize(
    ("kind", "placement_id", "event_id"),
    [
        ("insert", UUID(int=1), None),
        ("patch", UUID(int=2), "patch-target"),
        ("delete", UUID(int=3), "delete-target"),
        ("move", UUID(int=4), "move-target"),
    ],
)
def test_failure_at_each_operation_rolls_back_completed_prefix(
    monkeypatch: pytest.MonkeyPatch, kind: str, placement_id: UUID, event_id: str | None
) -> None:
    port = _port()
    patch_ref = port.insert_event("primary", _body(2, title="Before patch"))
    delete_ref = port.insert_event("primary", _body(3, title="Before delete", offset_min=60))
    move_ref = port.insert_event("primary", _body(4, title="Before move", offset_min=120))
    before_state = _snapshot(port)
    ids = {
        "patch-target": patch_ref.id,
        "delete-target": delete_ref.id,
        "move-target": move_ref.id,
    }
    ops = [
        Op("insert", UUID(int=1), "primary", body=_body(1, title="New")),
        Op(
            "patch",
            UUID(int=2),
            "primary",
            event_id=patch_ref.id,
            body=_body(2, title="Changed"),
            before=_body(2, title="Before patch"),
        ),
        Op(
            "delete",
            UUID(int=3),
            "primary",
            event_id=delete_ref.id,
            before=_body(3, title="Before delete", offset_min=60),
        ),
        Op(
            "move",
            UUID(int=4),
            "primary",
            event_id=move_ref.id,
            destination_calendar_id="work",
        ),
    ]
    if event_id is not None:
        target_id = ids[event_id]
        method_name = {
            "patch": "patch_event",
            "delete": "delete_event",
            "move": "move_event",
        }[kind]
        method = getattr(port, method_name)
        failures_left = 2

        def fail_target(*args: object, **kwargs: object):
            nonlocal failures_left
            matches = target_id in args
            if matches and failures_left:
                failures_left -= 1
                raise GoogleApiError(503, "injected failure")
            return method(*args, **kwargs)

        monkeypatch.setattr(port, method_name, fail_target)
    else:
        port.fail_next(2, "insert_event")
    monkeypatch.setattr(calendar_writer.time, "sleep", lambda _seconds: None)

    with pytest.raises(ApplyFailed) as raised:
        calendar_writer.execute(ops, port)

    assert raised.value.op.kind == kind
    result = calendar_writer.rollback(raised.value.journal, port)
    assert result.errors == ()
    assert _snapshot(port) == before_state


def test_execute_retries_once_and_failed_rollback_reports_all_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    port = _port()
    port.fail_next(1, "insert_event")
    sleeps: list[float] = []
    monkeypatch.setattr(calendar_writer.time, "sleep", sleeps.append)
    journal = calendar_writer.execute(
        [Op("insert", UUID(int=9), "primary", body=_body(9))],
        port,
    )
    assert sleeps == [calendar_writer.WRITE_RETRY_DELAY_SEC]

    port.fail_next(2, "delete_event")
    result = calendar_writer.rollback(journal, port)

    assert result.errors == (f"{UUID(int=9)}: HTTP 503",)
