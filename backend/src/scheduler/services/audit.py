"""Append settings and security audit rows with actor identity."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID, AuditEntry
from scheduler.services.actor import ActorContext


def record(
    actor: ActorContext,
    session: Session,
    area: str,
    action: str,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> AuditEntry:
    """Append one audit entry with before/after snapshots."""
    entry = AuditEntry(
        user_id=OWNER_ID,
        actor=actor.actor,
        area=area,
        action=action,
        before=before,
        after=after,
    )
    session.add(entry)
    session.flush()
    return entry
