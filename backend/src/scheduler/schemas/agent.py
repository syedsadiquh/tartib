"""Request and response bodies for agent access (BE-21, AGT-2..11)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AgentTokenIn(BaseModel):
    """Create a token; limits default to the ``agent`` settings section."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    scopes: list[str] = Field(
        min_length=1,
        description="Any of read, tasks.create, tasks.edit, blocks.move, plan.apply.",
    )
    auto_approve: list[str] = Field(
        default_factory=list,
        description="Scopes this token may use without approval; a subset of `scopes`.",
    )
    rate_limit_per_hour: int | None = Field(default=None, ge=1)
    daily_cap: int | None = Field(default=None, ge=1)
    batch_max: int | None = Field(default=None, ge=1)


class AgentTokenPatch(BaseModel):
    """Edit a token; the actor string of already-written records keeps the old name."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=80)
    scopes: list[str] | None = None
    auto_approve: list[str] | None = None
    rate_limit_per_hour: int | None = Field(default=None, ge=1)
    daily_cap: int | None = Field(default=None, ge=1)
    batch_max: int | None = Field(default=None, ge=1)


class AgentTokenOut(BaseModel):
    """A token as it is listed; the plaintext is not recoverable."""

    id: UUID
    name: str
    prefix: str
    scopes: list[str]
    auto_approve: list[str]
    rate_limit_per_hour: int
    daily_cap: int
    batch_max: int
    status: str
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime


class AgentTokenCreatedOut(AgentTokenOut):
    """The one response that carries the plaintext token."""

    token: str = Field(description="Shown once; store it now, it cannot be read again.")


class AgentTokensOut(BaseModel):
    tokens: list[AgentTokenOut]


class AgentActivityRowOut(BaseModel):
    """One request the token made, with what it produced."""

    ts: datetime
    method: str
    path: str
    status: int
    rows: int
    held: bool = Field(description="True when the action was stored as a proposal (202).")


class AgentActivityOut(BaseModel):
    activity: list[AgentActivityRowOut]


class AgentProposalOut(BaseModel):
    """An action an agent asked for and the owner has not answered yet."""

    id: UUID
    token_id: UUID
    scope: str
    kind: str
    summary: str
    payload: dict[str, Any]
    status: str
    result: dict[str, Any] | None = None
    created_at: datetime
    decided_at: datetime | None = None


class AgentProposalsOut(BaseModel):
    proposals: list[AgentProposalOut]


class HeldOut(BaseModel):
    """The 202 an agent gets when its scope is not auto-approved."""

    held: bool = True
    proposal_id: UUID


class ProposalDecisionOut(BaseModel):
    """Outcome of approving or rejecting a proposal."""

    proposal: AgentProposalOut
    result: dict[str, Any] | None = None
