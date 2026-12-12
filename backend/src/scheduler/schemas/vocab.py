"""Request and response contracts for the editable field vocabularies."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

VocabKind = Literal["subject", "priority", "effort", "split_mode"]


class VocabItemOut(BaseModel):
    """A stored vocabulary option."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    kind: VocabKind
    key: str
    label: str
    sort: int
    enabled: bool
    meta: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class VocabListOut(BaseModel):
    """Ordered vocabulary options for one kind."""

    items: list[VocabItemOut]


class VocabCreateIn(BaseModel):
    """Create a stable-key vocabulary option."""

    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=200)
    meta: dict[str, Any] = Field(default_factory=dict)


class VocabPatchIn(BaseModel):
    """Rename a label or update kind-specific metadata."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=200)
    meta: dict[str, Any] | None = None


class VocabReorderIn(BaseModel):
    """Replace the complete order for one vocabulary kind."""

    model_config = ConfigDict(extra="forbid")

    ids: list[UUID]
