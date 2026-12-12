"""Enqueue background work from API and service transactions."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.models import Job


def enqueue(
    session: Session,
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    run_after: datetime | None = None,
    dedupe_key: str | None = None,
    max_attempts: int = 3,
    merge_released: bool = False,
) -> None:
    """Add a queued job, coalescing queued jobs that share a non-null key."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    values: dict[str, Any] = {
        "kind": kind,
        "payload": payload or {},
        "run_after": run_after or now(),
        "dedupe_key": dedupe_key,
        "max_attempts": max_attempts,
    }
    if dedupe_key is None:
        session.add(Job(**values))
        session.flush()
        return

    # Must match `ix_job_dedupe_queued` verbatim: a bind parameter here makes the inference
    # predicate unmatchable once psycopg prepares the statement, and PostgreSQL then rejects
    # the ON CONFLICT with InvalidColumnReference.
    queued_predicate = text("status = 'queued' AND dedupe_key IS NOT NULL")
    statement = insert(Job).values(**values)
    update_values: dict[str, Any] = {
        "run_after": func.greatest(Job.run_after, statement.excluded.run_after),
        "payload": statement.excluded.payload,
    }
    if merge_released:
        update_values["payload"] = text(
            "jsonb_set(EXCLUDED.payload, '{released}', "
            "COALESCE(job.payload->'released', '[]'::jsonb) || "
            "COALESCE(EXCLUDED.payload->'released', '[]'::jsonb))"
        )
    statement = statement.on_conflict_do_update(
        index_elements=[Job.dedupe_key],
        index_where=queued_predicate,
        set_=update_values,
    )
    session.execute(statement)


def enqueue_replan(
    session: Session,
    trigger: str,
    debounce_sec: int,
    released: list[dict[str, str]] | None = None,
) -> None:
    """Queue one debounced replan; later triggers move its run time forward."""
    if debounce_sec < 0:
        raise ValueError("debounce_sec cannot be negative")
    enqueue(
        session,
        "replan",
        {"trigger": trigger, "released": released or []},
        run_after=now() + timedelta(seconds=debounce_sec),
        dedupe_key="replan",
        merge_released=True,
    )
