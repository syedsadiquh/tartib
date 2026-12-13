"""Agent tokens, their limits, auto-approval and held proposals (BE-21, AGT-1..11).

The rules live here; the router owns HTTP. Three ideas hold the package together:

* **A token is never stored.** Only ``sha256`` and a display prefix are. The plaintext is
  returned once, by :func:`create`.
* **Auto-approve is per scope, never global** (AGT-4). :func:`gate` decides, for one mutating
  call, whether the token may act now — and if not, it stores the exact payload as an
  ``agent_proposal`` and hands the caller a :class:`Held`.
* **Replay is the same service call.** Approving a proposal re-enters the ordinary service
  with actor ``agent:<name>`` and ``auto_approved=False``, so an approved action is identical
  to a user's action except for its attribution (AGT-1, AGT-6).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from scheduler.auth import agent_tokens
from scheduler.auth import scopes as scope_rules
from scheduler.clock import now
from scheduler.constants import AGENT_RATE_WINDOW_MIN
from scheduler.models import OWNER_ID, AgentProposal, AgentRequestLog, AgentToken
from scheduler.schemas.agent import (
    AgentActivityOut,
    AgentActivityRowOut,
    AgentProposalOut,
    AgentProposalsOut,
    AgentTokenCreatedOut,
    AgentTokenIn,
    AgentTokenOut,
    AgentTokenPatch,
    AgentTokensOut,
    ProposalDecisionOut,
)
from scheduler.services.actor import ActorContext
from scheduler.services.settings import get_settings

logger = logging.getLogger(__name__)

#: The user the single owner's tokens belong to.
OWNER_ACTOR = ActorContext("user")


class AgentError(RuntimeError):
    """A rejected agent request, with the HTTP status and Retry-After it implies."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 403,
        *,
        retry_after: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retry_after = retry_after
        self.details = details or {}


@dataclass(frozen=True, slots=True)
class Held:
    """The action was stored as a proposal instead of executed (AGT-4)."""

    proposal_id: UUID


def _token_out(row: AgentToken) -> AgentTokenOut:
    return AgentTokenOut(
        id=row.id,
        name=row.name,
        prefix=row.token_prefix,
        scopes=list(row.scopes),
        auto_approve=list(row.auto_approve),
        rate_limit_per_hour=row.rate_limit_per_hour,
        daily_cap=row.daily_cap,
        batch_max=row.batch_max,
        status=row.status,
        last_used_at=row.last_used_at,
        revoked_at=row.revoked_at,
        created_at=row.created_at,
    )


def _proposal_out(row: AgentProposal) -> AgentProposalOut:
    return AgentProposalOut(
        id=row.id,
        token_id=row.token_id,
        scope=row.scope,
        kind=row.kind,
        summary=row.summary,
        payload=dict(row.payload),
        status=row.status,
        result=dict(row.result) if row.result is not None else None,
        created_at=row.created_at,
        decided_at=row.decided_at,
    )


def _user_only(actor: ActorContext) -> None:
    if actor.is_agent:
        raise AgentError("FORBIDDEN_SCOPE", "Agent tokens are managed by the owner only.")


# ---------- token management (AGT-2, AGT-9, AGT-10) ------------------------------


def create(actor: ActorContext, session: Session, payload: AgentTokenIn) -> AgentTokenCreatedOut:
    """Mint a token and return the plaintext exactly once."""
    _user_only(actor)
    settings = get_settings(session)
    try:
        granted = scope_rules.validate(payload.scopes)
        auto = scope_rules.subset(payload.auto_approve, granted) if payload.auto_approve else []
    except scope_rules.ScopeError as error:
        raise AgentError("INVALID_SCOPE", str(error), 422) from error
    taken = session.scalar(select(AgentToken.id).where(AgentToken.name == payload.name))
    if taken is not None:
        raise AgentError("TOKEN_NAME_TAKEN", f"A token named '{payload.name}' already exists.", 409)
    plaintext = agent_tokens.mint()
    row = AgentToken(
        user_id=OWNER_ID,
        name=payload.name,
        token_prefix=agent_tokens.display(plaintext),
        token_hash=agent_tokens.digest(plaintext),
        scopes=granted,
        auto_approve=auto,
        rate_limit_per_hour=payload.rate_limit_per_hour
        or settings.agent.default_rate_limit_per_hour,
        daily_cap=payload.daily_cap or settings.agent.default_daily_cap,
        batch_max=payload.batch_max or settings.agent.default_batch_max,
    )
    session.add(row)
    session.flush()
    return AgentTokenCreatedOut(**_token_out(row).model_dump(), token=plaintext)


def list_tokens(actor: ActorContext, session: Session) -> AgentTokensOut:
    """Every token, active and revoked, newest last."""
    _user_only(actor)
    rows = session.scalars(
        select(AgentToken).order_by(AgentToken.created_at, AgentToken.name)
    ).all()
    return AgentTokensOut(tokens=[_token_out(row) for row in rows])


def patch_token(
    actor: ActorContext, session: Session, token_id: UUID, payload: AgentTokenPatch
) -> AgentTokenOut:
    """Edit scopes, auto-approve, limits or the name; history keeps the old actor string."""
    _user_only(actor)
    row = _require_token(session, token_id)
    fields = payload.model_dump(exclude_unset=True)
    try:
        if "scopes" in fields and fields["scopes"] is not None:
            row.scopes = scope_rules.validate(fields["scopes"])
            row.auto_approve = scope_rules.subset(row.auto_approve, row.scopes)
        if "auto_approve" in fields and fields["auto_approve"] is not None:
            row.auto_approve = scope_rules.subset(fields["auto_approve"], row.scopes)
    except scope_rules.ScopeError as error:
        raise AgentError("INVALID_SCOPE", str(error), 422) from error
    for field in ("name", "rate_limit_per_hour", "daily_cap", "batch_max"):
        if fields.get(field) is not None:
            setattr(row, field, fields[field])
    session.flush()
    return _token_out(row)


def _require_token(session: Session, token_id: UUID) -> AgentToken:
    row = session.get(AgentToken, token_id)
    if row is None:
        raise AgentError("TOKEN_NOT_FOUND", "No such agent token.", 404)
    return row


def revoke(actor: ActorContext, session: Session, token_id: UUID) -> AgentTokenOut:
    """Revoke forward-only: the row stays, past attribution stays (AGT-9)."""
    _user_only(actor)
    row = _require_token(session, token_id)
    if row.status != "revoked":
        row.status = "revoked"
        row.revoked_at = now()
        session.flush()
    return _token_out(row)


# ---------- request authentication and limits (AGT-10) ---------------------------


def _day_start(session: Session) -> datetime:
    from zoneinfo import ZoneInfo

    settings = get_settings(session)
    zone = ZoneInfo(settings.general.timezone)
    today = now().astimezone(zone).date()
    return datetime.combine(today, datetime.min.time(), tzinfo=zone)


def authenticate(session: Session, token: str, *, method: str, path: str) -> ActorContext:
    """Resolve a bearer token, enforce both limits and log the request."""
    row = agent_tokens.resolve(session, token)
    if row is None:
        raise AgentError("AGENT_TOKEN_INVALID", "The agent token is unknown or revoked.", 401)
    window_start = now() - timedelta(minutes=AGENT_RATE_WINDOW_MIN)
    hourly = session.scalar(
        select(func.count())
        .select_from(AgentRequestLog)
        .where(AgentRequestLog.token_id == row.id, AgentRequestLog.ts >= window_start)
    )
    if (hourly or 0) >= row.rate_limit_per_hour:
        raise AgentError(
            "AGENT_RATE_LIMITED",
            f"This token is limited to {row.rate_limit_per_hour} requests an hour.",
            429,
            retry_after=AGENT_RATE_WINDOW_MIN * 60,
            details={"limit": row.rate_limit_per_hour, "used": hourly},
        )
    daily = session.scalar(
        select(func.coalesce(func.sum(AgentRequestLog.rows), 0)).where(
            AgentRequestLog.token_id == row.id, AgentRequestLog.ts >= _day_start(session)
        )
    )
    if (daily or 0) >= row.daily_cap:
        raise AgentError(
            "AGENT_DAILY_CAP",
            f"This token is limited to {row.daily_cap} rows a day.",
            429,
            retry_after=AGENT_RATE_WINDOW_MIN * 60,
            details={"cap": row.daily_cap, "used": int(daily or 0)},
        )
    row.last_used_at = now()
    session.add(AgentRequestLog(token_id=row.id, method=method, path=path, status=0, rows=1))
    session.flush()
    return ActorContext(f"agent:{row.name}", auto_approved=False, token_id=row.id)


def record_outcome(session: Session, token_id: UUID, status: int, *, rows: int = 1) -> None:
    """Fill in the status and row count of the request this token just made."""
    log = session.scalar(
        select(AgentRequestLog)
        .where(AgentRequestLog.token_id == token_id, AgentRequestLog.status == 0)
        .order_by(AgentRequestLog.id.desc())
        .with_for_update()
    )
    if log is None:
        return
    log.status = status
    log.rows = rows


def require_scope(actor: ActorContext, session: Session, scope: str) -> None:
    """Agents need the scope; the owner holds every scope."""
    if not actor.is_agent:
        return
    row = _require_token(session, actor.token_id) if actor.token_id else None
    if row is None or scope not in row.scopes:
        raise AgentError("FORBIDDEN_SCOPE", f"This token does not hold '{scope}'.")


def gate(
    actor: ActorContext,
    session: Session,
    *,
    scope: str,
    kind: str,
    payload: dict[str, Any],
    summary: str,
) -> ActorContext | Held:
    """Decide whether an agent may act now: execute (auto) or hold as a proposal (AGT-4)."""
    if not actor.is_agent:
        return actor
    if actor.token_id is None:
        # An agent actor with no token row cannot hold a proposal (``token_id`` is NOT
        # NULL), so whoever constructed this context has already decided it may act.
        return actor
    row = _require_token(session, actor.token_id)
    if row is None or row.status != "active":
        raise AgentError("AGENT_TOKEN_INVALID", "The agent token is revoked.", 401)
    if scope not in row.scopes:
        raise AgentError("FORBIDDEN_SCOPE", f"This token does not hold '{scope}'.")
    if scope in row.auto_approve:
        return replace(actor, auto_approved=True)
    proposal = AgentProposal(
        user_id=OWNER_ID,
        token_id=row.id,
        scope=scope,
        kind=kind,
        payload=payload,
        summary=summary,
        status="pending",
    )
    session.add(proposal)
    session.flush()
    record_outcome(session, row.id, 202)
    logger.info("agent action held: token=%s scope=%s kind=%s", row.name, scope, kind)
    return Held(proposal_id=proposal.id)


# ---------- proposals (AGT-4, AGT-11) -------------------------------------------


def proposals(session: Session, *, status: str | None = "pending") -> AgentProposalsOut:
    """Proposals waiting for the owner, or a given status."""
    statement = select(AgentProposal).order_by(AgentProposal.created_at.desc())
    if status is not None:
        statement = statement.where(AgentProposal.status == status)
    return AgentProposalsOut(proposals=[_proposal_out(row) for row in session.scalars(statement)])


def _decide(session: Session, proposal_id: UUID, status: str) -> AgentProposal:
    row = session.get(AgentProposal, proposal_id)
    if row is None:
        raise AgentError("PROPOSAL_NOT_FOUND", "No such proposal.", 404)
    if row.status != "pending":
        raise AgentError("PROPOSAL_DECIDED", f"This proposal is already {row.status}.", 409)
    row.status = status
    row.decided_at = now()
    return row


def approve(session: Session, proposal_id: UUID) -> ProposalDecisionOut:
    """Replay the stored payload through the ordinary service, marked as an agent's action."""
    row = _decide(session, proposal_id, "approved")
    token = _require_token(session, row.token_id)
    actor = ActorContext(f"agent:{token.name}", auto_approved=False, token_id=token.id)
    try:
        result = _replay(actor, session, row)
    except Exception as error:  # noqa: BLE001 — a failed replay must not lose the proposal
        session.rollback()
        raise AgentError(
            "PROPOSAL_REPLAY_FAILED",
            f"The action failed when replayed: {type(error).__name__}",
            422,
        ) from error
    row.result = result
    session.flush()
    record_outcome(session, token.id, 200, rows=1)
    return ProposalDecisionOut(proposal=_proposal_out(row), result=result)


def reject(session: Session, proposal_id: UUID) -> ProposalDecisionOut:
    """Refuse a proposal; nothing is written to the schedule."""
    row = _decide(session, proposal_id, "rejected")
    session.flush()
    return ProposalDecisionOut(proposal=_proposal_out(row), result=None)


def _replay(actor: ActorContext, session: Session, row: AgentProposal) -> dict[str, Any]:
    """Re-enter the service that owns the proposal's kind (AGT-1: no second code path)."""
    from scheduler.schemas.placements import PlacementMoveIn
    from scheduler.schemas.tasks import TaskIn, TaskPatch
    from scheduler.services import apply as apply_service
    from scheduler.services import placements as placements_service
    from scheduler.services import tasks as tasks_service

    payload = row.payload
    if row.kind == "task_create":
        created = tasks_service.create(actor, session, TaskIn(**payload))
        return {"task_id": str(created.id)}
    if row.kind == "task_edit":
        tasks_service.update(
            actor, session, UUID(str(payload["task_id"])), TaskPatch(**payload["patch"])
        )
        return {"task_id": str(payload["task_id"]), "changed": sorted(payload["patch"])}
    if row.kind == "block_move":
        moved = placements_service.move(
            actor,
            session,
            UUID(str(payload["placement_id"])),
            PlacementMoveIn(**payload["move"]).start,
            PlacementMoveIn(**payload["move"]).end,
        )
        return {"placement_id": str(payload["placement_id"]), "moved": moved is not None}
    if row.kind == "plan_apply":
        run = apply_service.apply(
            actor,
            session,
            UUID(str(payload["plan_run_id"])),
            list(payload["accept"]),
            confirm=True,
        )
        return {"plan_run_id": str(run.id), "status": run.status}
    if row.kind == "bulk_create":
        from scheduler.services.capture import bulk as capture_bulk  # noqa: PLC0415

        batch = capture_bulk.get_batch(session, UUID(str(payload["batch_id"])))
        outcome = capture_bulk.commit(actor, session, batch.id)
        created = [item for item in outcome.results if item.status == "created"]
        return {
            "batch_id": str(batch.id),
            "created": len(created),
            "rejected": len(outcome.results) - len(created),
        }
    raise AgentError("PROPOSAL_UNSUPPORTED", f"'{row.kind}' cannot be replayed.", 422)


# ---------- activity (AGT-7, AGT-8) ----------------------------------------------


def activity(
    session: Session, *, token_id: UUID | None = None, limit: int = 50
) -> AgentActivityOut:
    """The last N requests, newest first, with whether each was held."""
    statement = select(AgentRequestLog).order_by(AgentRequestLog.id.desc()).limit(limit)
    if token_id is not None:
        statement = statement.where(AgentRequestLog.token_id == token_id)
    rows: Iterable[AgentRequestLog] = session.scalars(statement)
    return AgentActivityOut(
        activity=[
            AgentActivityRowOut(
                ts=row.ts,
                method=row.method,
                path=row.path,
                status=row.status or 200,
                rows=row.rows,
                held=row.status == 202,
            )
            for row in rows
        ]
    )
