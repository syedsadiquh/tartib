"""Append per-entity history rows with actor provenance."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID, Activity
from scheduler.services.actor import ActorContext


def record(
    actor: ActorContext,
    session: Session,
    entity_type: str,
    entity_id: UUID | None,
    kind: str,
    summary: str,
    data: dict[str, Any] | None = None,
) -> Activity:
    """Append one immutable history entry for the single owner."""
    entry = Activity(
        user_id=OWNER_ID,
        entity_type=entity_type,
        entity_id=entity_id,
        kind=kind,
        summary=summary,
        data=data or {},
        actor=actor.actor,
        auto_approved=actor.auto_approved,
    )
    session.add(entry)
    session.flush()
    return entry
