"""Actor identity and attribution helpers shared by mutating services."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ActorContext:
    """Resolved caller identity carried through every mutating service call."""

    actor: str
    auto_approved: bool = False
    token_id: UUID | None = None

    @property
    def is_agent(self) -> bool:
        """Whether this action came from an external agent token."""
        return self.actor.startswith("agent:")


def stamp(actor: ActorContext, obj: Any, *, created: bool = False) -> None:
    """Stamp creation and/or update attribution columns on a data model object."""
    stamped = False
    if created and hasattr(obj, "created_by"):
        obj.created_by = actor.actor
        stamped = True
    if created and hasattr(obj, "created_auto_approved"):
        obj.created_auto_approved = actor.auto_approved
        stamped = True
    if hasattr(obj, "updated_by"):
        obj.updated_by = actor.actor
        stamped = True
    if hasattr(obj, "updated_auto_approved"):
        obj.updated_auto_approved = actor.auto_approved
        stamped = True
    if not stamped:
        raise TypeError(f"{type(obj).__name__} has no attribution columns")
