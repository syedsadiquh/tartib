"""Execute and reverse calendar operations through the IN-04 CalendarPort."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

from scheduler.integrations.google.port import CalendarPort, EventBody, GoogleApiError

logger = logging.getLogger(__name__)

WRITE_RETRY_DELAY_SEC = 1.0


@dataclass(frozen=True, slots=True)
class Op:
    """One calendar operation; calendar_id is source for move operations."""

    kind: Literal["insert", "patch", "delete", "move"]
    placement_id: UUID
    calendar_id: str
    event_id: str | None = None
    body: EventBody | None = None
    before: EventBody | None = None
    destination_calendar_id: str | None = None


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """Provider-side effect needed to reverse one completed operation."""

    kind: Literal["insert", "patch", "delete", "move"]
    placement_id: UUID
    calendar_id: str
    event_id: str
    etag: str | None = None
    before: EventBody | None = None
    destination_calendar_id: str | None = None


@dataclass(slots=True)
class Journal:
    """Completed operations in forward order; rollback walks them in reverse."""

    entries: list[JournalEntry] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class RollbackResult:
    """Rollback errors and new provider IDs for events re-created after deletion."""

    errors: tuple[str, ...]
    restored_event_ids: dict[UUID, str]


class ApplyFailed(RuntimeError):
    """An operation failed twice; the caller must roll back the completed journal."""

    def __init__(self, journal: Journal, op: Op, error: GoogleApiError) -> None:
        super().__init__(f"Calendar operation {op.kind} failed after retry (HTTP {error.status}).")
        self.journal = journal
        self.op = op
        self.error = error


def _execute_one(op: Op, port: CalendarPort) -> JournalEntry:
    if op.kind == "insert":
        if op.body is None:
            raise ValueError("insert requires an event body")
        result = port.insert_event(op.calendar_id, op.body)
        return JournalEntry(op.kind, op.placement_id, op.calendar_id, result.id, result.etag)
    if op.kind == "patch":
        if op.event_id is None or op.body is None or op.before is None:
            raise ValueError("patch requires event_id, body and before")
        result = port.patch_event(op.calendar_id, op.event_id, op.body)
        return JournalEntry(
            op.kind,
            op.placement_id,
            op.calendar_id,
            result.id,
            result.etag,
            op.before,
        )
    if op.kind == "delete":
        if op.event_id is None or op.before is None:
            raise ValueError("delete requires event_id and before")
        port.delete_event(op.calendar_id, op.event_id)
        return JournalEntry(
            op.kind,
            op.placement_id,
            op.calendar_id,
            op.event_id,
            before=op.before,
        )
    if op.event_id is None or op.destination_calendar_id is None:
        raise ValueError("move requires event_id and destination_calendar_id")
    result = port.move_event(op.calendar_id, op.event_id, op.destination_calendar_id)
    return JournalEntry(
        op.kind,
        op.placement_id,
        op.calendar_id,
        result.id,
        result.etag,
        destination_calendar_id=op.destination_calendar_id,
    )


def execute(ops: list[Op], port: CalendarPort) -> Journal:
    """Apply operations in order, retrying each Google API failure once."""
    journal = Journal()
    for op in ops:
        try:
            entry = _execute_one(op, port)
        except GoogleApiError:
            time.sleep(WRITE_RETRY_DELAY_SEC)
            try:
                entry = _execute_one(op, port)
            except GoogleApiError as exc:
                raise ApplyFailed(journal, op, exc) from exc
        journal.entries.append(entry)
    return journal


def rollback(journal: Journal, port: CalendarPort) -> RollbackResult:
    """Attempt every inverse operation and report any failures without hiding them."""
    errors: list[str] = []
    restored_event_ids: dict[UUID, str] = {}
    for entry in reversed(journal.entries):
        try:
            if entry.kind == "insert":
                port.delete_event(entry.calendar_id, entry.event_id)
            elif entry.kind == "patch":
                if entry.before is None:
                    raise ValueError("patch journal entry is missing its before body")
                port.patch_event(entry.calendar_id, entry.event_id, entry.before)
            elif entry.kind == "delete":
                if entry.before is None:
                    raise ValueError("delete journal entry is missing its before body")
                ref = port.insert_event(entry.calendar_id, entry.before)
                restored_event_ids[entry.placement_id] = ref.id
            else:
                if entry.destination_calendar_id is None:
                    raise ValueError("move journal entry is missing its destination calendar")
                port.move_event(
                    entry.destination_calendar_id,
                    entry.event_id,
                    entry.calendar_id,
                )
        except GoogleApiError as exc:
            errors.append(f"{entry.placement_id}: HTTP {exc.status}")
        except ValueError as exc:
            errors.append(f"{entry.placement_id}: {exc}")
    if errors:
        logger.critical(
            "Calendar rollback incomplete; manual repair required (placement errors: %s)",
            ", ".join(errors),
        )
    return RollbackResult(tuple(errors), restored_event_ids)
