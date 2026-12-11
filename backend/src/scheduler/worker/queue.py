"""Postgres-backed queue poller with skip-locked claims and retry backoff."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from scheduler.clock import now
from scheduler.db import SessionLocal
from scheduler.models import Job

logger = logging.getLogger(__name__)

JobHandler = Callable[[Session, Job], None]
HandlerRegistry = Mapping[str, JobHandler]
POLL_INTERVAL_SECONDS = 1
MAX_JOBS_PER_TICK = 10


class UnknownJobKind(RuntimeError):
    """Raised when a job's owning package has not registered its handler."""


def claim_one(session: Session) -> Job | None:
    """Atomically claim the earliest due job; concurrent workers skip its row lock."""
    candidate = (
        select(Job.id)
        .where(Job.status == "queued", Job.run_after <= now())
        .order_by(Job.run_after, Job.id)
        .with_for_update(skip_locked=True)
        .limit(1)
        .scalar_subquery()
    )
    statement = (
        update(Job)
        .where(Job.id == candidate)
        .values(status="running", started_at=now(), attempts=Job.attempts + 1)
        .returning(Job)
    )
    return session.execute(statement).scalar_one_or_none()


def process_one(
    registry: HandlerRegistry,
    *,
    factory: sessionmaker[Session] = SessionLocal,
) -> bool:
    """Claim and process one due job. Returns whether a job was found."""
    with session_scope_from(factory) as session:
        claimed = claim_one(session)
        if claimed is None:
            return False
        job_id = claimed.id
        kind = claimed.kind
        payload: dict[str, Any] = dict(claimed.payload)
        attempts = claimed.attempts
        max_attempts = claimed.max_attempts

    try:
        handler = registry.get(kind)
        if handler is None:
            raise UnknownJobKind(kind)
        with session_scope_from(factory) as session:
            job = session.get(Job, job_id)
            if job is None:
                raise RuntimeError("claimed job disappeared")
            job.payload = payload
            handler(session, job)
            job.status = "done"
            job.finished_at = now()
            job.last_error = None
    except Exception as exc:
        _record_failure(job_id, attempts, max_attempts, exc, factory)
    return True


def _record_failure(
    job_id: UUID,
    attempts: int,
    max_attempts: int,
    error: Exception,
    factory: sessionmaker[Session],
) -> None:
    # Keep exception messages out of persistent logs; integrations can include credentials.
    safe_error = type(error).__name__[:200]
    with session_scope_from(factory) as session:
        job = session.get(Job, job_id)
        if job is None:
            logger.warning("job disappeared after failure (id=%s)", job_id)
            return
        job.last_error = safe_error
        if attempts < max_attempts:
            job.status = "queued"
            job.run_after = now() + timedelta(seconds=30 * (2**attempts))
        else:
            job.status = "failed"
            job.finished_at = now()
            logger.warning(
                "job permanently failed (id=%s kind=%s error=%s)",
                job_id,
                job.kind,
                safe_error,
            )


@contextmanager
def session_scope_from(factory: sessionmaker[Session]) -> Iterator[Session]:
    """Session transaction context using the supplied factory (also used by tests)."""
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def drain_once(
    registry: HandlerRegistry,
    *,
    factory: sessionmaker[Session] = SessionLocal,
    limit: int = MAX_JOBS_PER_TICK,
) -> int:
    """Process at most ``limit`` due jobs in a single poll tick."""
    processed = 0
    while processed < limit and process_one(registry, factory=factory):
        processed += 1
    return processed


def poll(
    registry: HandlerRegistry,
    stop: threading.Event,
    *,
    factory: sessionmaker[Session] = SessionLocal,
) -> None:
    """Poll once per second, draining a bounded batch each tick."""
    while not stop.is_set():
        drain_once(registry, factory=factory)
        stop.wait(POLL_INTERVAL_SECONDS)
