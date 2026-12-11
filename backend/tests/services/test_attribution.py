"""BE-02 actor identity, attribution stamping and append-only writers."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID
from scheduler.services import activity, audit
from scheduler.services.actor import ActorContext, stamp


@dataclass
class AttributedRecord:
    created_by: str = ""
    created_auto_approved: bool = False
    updated_by: str = ""
    updated_auto_approved: bool = False


def test_stamp_on_create_sets_creation_and_update_attribution() -> None:
    record = AttributedRecord()
    actor = ActorContext("agent:study-assistant", auto_approved=True)

    stamp(actor, record, created=True)

    assert record.created_by == "agent:study-assistant"
    assert record.created_auto_approved is True
    assert record.updated_by == "agent:study-assistant"
    assert record.updated_auto_approved is True


def test_stamp_on_update_preserves_creation_attribution() -> None:
    record = AttributedRecord(
        created_by="agent:study-assistant",
        created_auto_approved=True,
        updated_by="agent:study-assistant",
        updated_auto_approved=True,
    )

    stamp(ActorContext("user"), record)

    assert record.created_by == "agent:study-assistant"
    assert record.created_auto_approved is True
    assert record.updated_by == "user"
    assert record.updated_auto_approved is False


def test_agent_actor_format_is_recognized() -> None:
    assert ActorContext("agent:study-assistant").is_agent is True
    assert ActorContext("user").is_agent is False


def test_activity_record_persists_actor_and_auto_approval(db_session: Session) -> None:
    task_id = UUID("11111111-1111-4111-8111-111111111111")
    actor = ActorContext("agent:study-assistant", auto_approved=True)

    entry = activity.record(
        actor,
        db_session,
        "task",
        task_id,
        "created",
        "Created by study assistant",
        {"title": "Review notes"},
    )

    assert entry.user_id == OWNER_ID
    assert entry.entity_id == task_id
    assert entry.actor == "agent:study-assistant"
    assert entry.auto_approved is True
    assert entry.data == {"title": "Review notes"}
    assert entry.ts is not None


def test_audit_record_persists_actor_and_snapshots(db_session: Session) -> None:
    actor = ActorContext("user")
    before = {"timezone": "UTC"}
    after = {"timezone": "Asia/Kolkata"}

    entry = audit.record(actor, db_session, "general", "update", before, after)

    assert entry.user_id == OWNER_ID
    assert entry.actor == "user"
    assert entry.area == "general"
    assert entry.action == "update"
    assert entry.before == before
    assert entry.after == after
    assert entry.ts is not None
