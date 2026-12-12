"""Undo API request and response shapes."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class UndoOut(BaseModel):
    """Opaque token and user-facing label for an undo action."""

    model_config = ConfigDict(extra="forbid")

    token: str
    label: str
    expires_at: datetime


class UndoResult(BaseModel):
    """Confirmation that the stored inverse operation completed."""

    undone: bool
