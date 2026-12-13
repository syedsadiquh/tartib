"""Agent access endpoints (BE-21): tokens, activity and held proposals.

Everything on this router is owner-only — an agent token can never manage tokens, read the
activity feed or approve its own proposal (AGT-3, AGT-9).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from scheduler.api.deps import get_actor, get_session
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.agent import (
    AgentActivityOut,
    AgentProposalOut,
    AgentProposalsOut,
    AgentTokenCreatedOut,
    AgentTokenIn,
    AgentTokenOut,
    AgentTokenPatch,
    AgentTokensOut,
    ProposalDecisionOut,
)
from scheduler.services import agents
from scheduler.services.actor import ActorContext

router = APIRouter(prefix=f"{API_PREFIX}/agent", tags=["agent"])

_UNAUTHORISED = {401: {"model": ErrorEnvelope, "description": "Authentication is required."}}
_AGENT_REFUSED = {
    403: {"model": ErrorEnvelope, "description": "Only the owner may manage agent access."}
}


def _error(exc: agents.AgentError) -> DomainError:
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after is not None else None
    return DomainError(exc.code, exc.message, exc.status, exc.details, headers=headers)


@router.get(
    "/tokens",
    response_model=AgentTokensOut,
    summary="List agent tokens",
    description="Every token, active and revoked. The plaintext is never returned after creation.",
    responses={**_UNAUTHORISED, **_AGENT_REFUSED},
)
def list_tokens(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> AgentTokensOut:
    """Return tokens with their scopes, auto-approve set and limits."""
    try:
        return agents.list_tokens(actor, session)
    except agents.AgentError as exc:
        raise _error(exc) from exc


@router.post(
    "/tokens",
    response_model=AgentTokenCreatedOut,
    status_code=201,
    summary="Create an agent token",
    description=(
        "Mints a `sch_` token and returns the plaintext **once**. Scopes are the five "
        "grantable permissions; `auto_approve` must be a subset and decides which mutating "
        "calls run without a proposal. Deleting tasks, editing habits and settings are not "
        "scopes and are rejected by name (AGT-3). Limits default to the `agent` settings "
        "section."
    ),
    responses={
        **_UNAUTHORISED,
        **_AGENT_REFUSED,
        409: {"model": ErrorEnvelope, "description": "The name is already taken."},
        422: {"model": ErrorEnvelope, "description": "A scope is unknown or never grantable."},
    },
)
def create_token(
    payload: AgentTokenIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> AgentTokenCreatedOut:
    """Create a token and reveal its plaintext once."""
    try:
        return agents.create(actor, session, payload)
    except agents.AgentError as exc:
        raise _error(exc) from exc


@router.patch(
    "/tokens/{token_id}",
    response_model=AgentTokenOut,
    summary="Edit an agent token",
    description=(
        "Scopes, auto-approve, limits and the name. Removing a scope also drops it from "
        "`auto_approve`. A rename does not rewrite history: records already written keep the "
        "old `agent:<name>` actor string (AGT-6)."
    ),
    responses={
        **_UNAUTHORISED,
        **_AGENT_REFUSED,
        404: {"model": ErrorEnvelope, "description": "No such token."},
        422: {"model": ErrorEnvelope, "description": "A scope is unknown or never grantable."},
    },
)
def patch_token(
    token_id: UUID,
    payload: AgentTokenPatch,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> AgentTokenOut:
    """Apply a partial edit to one token."""
    try:
        return agents.patch_token(actor, session, token_id, payload)
    except agents.AgentError as exc:
        raise _error(exc) from exc


@router.post(
    "/tokens/{token_id}/revoke",
    response_model=AgentTokenOut,
    summary="Revoke an agent token",
    description=(
        "Forward-only (AGT-9): the token stops working immediately, the row stays, and every "
        "record it wrote keeps its AI/AUTO markers."
    ),
    responses={**_UNAUTHORISED, **_AGENT_REFUSED, 404: {"model": ErrorEnvelope}},
)
def revoke_token(
    token_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> AgentTokenOut:
    """Revoke a token without touching past attribution."""
    try:
        return agents.revoke(actor, session, token_id)
    except agents.AgentError as exc:
        raise _error(exc) from exc


@router.get(
    "/activity",
    response_model=AgentActivityOut,
    summary="Read the agent activity feed",
    description=(
        "The last N requests across every token (or one, with `token_id`), newest first, each "
        "with whether it ran (`AUTO`) or was stored as a proposal (`HELD`)."
    ),
    responses={**_UNAUTHORISED, **_AGENT_REFUSED},
)
def read_activity(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    token_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> AgentActivityOut:
    """Return the request log joined with the outcome."""
    try:
        agents.list_tokens(actor, session)  # owner-only, and proves an agent is refused
    except agents.AgentError as exc:
        raise _error(exc) from exc
    return agents.activity(session, token_id=token_id, limit=limit)


@router.get(
    "/proposals",
    response_model=AgentProposalsOut,
    summary="List held agent proposals",
    description=(
        "Actions an agent asked for that its token may not auto-approve. `status=pending` by "
        "default; pass `status=` to read decided history."
    ),
    responses={**_UNAUTHORISED, **_AGENT_REFUSED},
)
def list_proposals(
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
    status: Annotated[str | None, Query()] = "pending",
) -> AgentProposalsOut:
    """Return proposals, pending by default."""
    if actor.is_agent:
        raise DomainError("FORBIDDEN_SCOPE", "Agent tokens are managed by the owner only.", 403)
    return agents.proposals(session, status=status or None)


@router.post(
    "/proposals/{proposal_id}/approve",
    response_model=ProposalDecisionOut,
    summary="Approve a held action",
    description=(
        "Replays the stored payload through the service that owns its kind, with actor "
        "`agent:<name>` and `auto_approved=false`, so the record carries the AI marker and not "
        "the AUTO one (AGT-1, AGT-6, AGT-7)."
    ),
    responses={**_UNAUTHORISED, 404: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}},
)
def approve_proposal(
    proposal_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> ProposalDecisionOut:
    """Approve and replay one proposal."""
    if actor.is_agent:
        raise DomainError("FORBIDDEN_SCOPE", "Agent tokens cannot approve their own actions.", 403)
    try:
        return agents.approve(session, proposal_id)
    except agents.AgentError as exc:
        raise _error(exc) from exc


@router.post(
    "/proposals/{proposal_id}/reject",
    response_model=ProposalDecisionOut,
    summary="Reject a held action",
    description="Refuses the proposal; nothing reaches the schedule or Google.",
    responses={**_UNAUTHORISED, 404: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}},
)
def reject_proposal(
    proposal_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> ProposalDecisionOut:
    """Reject one proposal."""
    if actor.is_agent:
        raise DomainError("FORBIDDEN_SCOPE", "Agent tokens cannot decide their own proposals.", 403)
    try:
        return agents.reject(session, proposal_id)
    except agents.AgentError as exc:
        raise _error(exc) from exc


__all__ = ["AgentProposalOut", "router"]
