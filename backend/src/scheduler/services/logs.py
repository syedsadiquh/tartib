"""Filtered engine log and activity reads (BE-18)."""

from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID, Activity, EngineLog
from scheduler.schemas.logs import (
    ActivityItemOut,
    ActivityListOut,
    EngineLogItemOut,
    EngineLogListOut,
)


class LogReadError(Exception):
    """A malformed log query that should be returned as a client error."""

    def __init__(self, code: str, message: str, status: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _encode_cursor(ts: datetime, row_id: int) -> str:
    raw = json.dumps({"ts": ts.isoformat(), "id": row_id}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        data = json.loads(raw)
        ts = datetime.fromisoformat(data["ts"])
        row_id = data["id"]
        if ts.tzinfo is None or not isinstance(row_id, int) or row_id < 1:
            raise ValueError("invalid cursor values")
        return ts, row_id
    except (ValueError, TypeError, KeyError, json.JSONDecodeError, binascii.Error) as exc:
        raise LogReadError("INVALID_CURSOR", "The log cursor is invalid.", 400) from exc


def _log_filters(
    *,
    category: str | None,
    rule: str | None,
    actor: str,
    subject_type: str | None,
    subject_id: UUID | None,
    from_ts: datetime | None,
    to_ts: datetime | None,
) -> list[Any]:
    clauses: list[Any] = [EngineLog.user_id == OWNER_ID]
    if category:
        clauses.append(EngineLog.category == category)
    if rule:
        clauses.append(EngineLog.rule == rule)
    if actor == "user" or actor == "engine":
        clauses.append(EngineLog.actor == actor)
    elif actor == "agent":
        clauses.append(EngineLog.actor.like("agent:%"))
    if subject_type:
        clauses.append(EngineLog.subject_type == subject_type)
    if subject_id:
        clauses.append(EngineLog.subject_id == subject_id)
    if from_ts:
        clauses.append(EngineLog.ts >= from_ts)
    if to_ts:
        clauses.append(EngineLog.ts <= to_ts)
    return clauses


def list_engine_log(
    session: Session,
    *,
    category: str | None = None,
    rule: str | None = None,
    actor: str = "any",
    subject_type: str | None = None,
    subject_id: UUID | None = None,
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> EngineLogListOut:
    """Return newest matching log rows with stable keyset paging."""
    if from_ts and from_ts.tzinfo is None or to_ts and to_ts.tzinfo is None:
        raise LogReadError("INVALID_TIME", "Log time filters must include a timezone.", 400)
    clauses = _log_filters(
        category=category,
        rule=rule,
        actor=actor,
        subject_type=subject_type,
        subject_id=subject_id,
        from_ts=from_ts,
        to_ts=to_ts,
    )
    counts = dict(
        session.execute(
            select(EngineLog.category, func.count(EngineLog.id))
            .where(*clauses)
            .group_by(EngineLog.category)
        ).all()
    )
    page_clauses = list(clauses)
    if cursor:
        last_ts, last_id = _decode_cursor(cursor)
        page_clauses.append(
            or_(EngineLog.ts < last_ts, and_(EngineLog.ts == last_ts, EngineLog.id < last_id))
        )
    rows = session.scalars(
        select(EngineLog)
        .where(*page_clauses)
        .order_by(EngineLog.ts.desc(), EngineLog.id.desc())
        .limit(limit + 1)
    ).all()
    has_more = len(rows) > limit
    page = rows[:limit]
    items = [
        EngineLogItemOut(
            id=row.id,
            ts=row.ts,
            rule=row.rule,
            category=row.category,
            title=row.title,
            detail=row.detail,
            effect=row.effect,
            actor=row.actor,
            is_ai=row.actor.startswith("agent:"),
            auto_approved=row.auto_approved,
            undo_token=row.undo_token,
        )
        for row in page
    ]
    next_cursor = _encode_cursor(page[-1].ts, page[-1].id) if has_more and page else None
    return EngineLogListOut(items=items, next_cursor=next_cursor, counts_by_category=counts)


def list_activity(
    session: Session,
    *,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    limit: int = 100,
) -> ActivityListOut:
    """Return newest matching task or habit activity rows."""
    clauses: list[Any] = [Activity.user_id == OWNER_ID]
    if entity_type:
        clauses.append(Activity.entity_type == entity_type)
    if entity_id:
        clauses.append(Activity.entity_id == entity_id)
    rows = session.scalars(
        select(Activity)
        .where(*clauses)
        .order_by(Activity.ts.desc(), Activity.id.desc())
        .limit(limit)
    ).all()
    return ActivityListOut(
        items=[
            ActivityItemOut(
                id=row.id,
                ts=row.ts,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                kind=row.kind,
                summary=row.summary,
                data=row.data,
                actor=row.actor,
                is_ai=row.actor.startswith("agent:"),
                auto_approved=row.auto_approved,
            )
            for row in rows
        ]
    )
