"""WK-01 enqueue, claim, retry and concurrent processing guarantees."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from scheduler.clock import reset, set_fixed
from scheduler.models import Job
from scheduler.services.jobs import enqueue, enqueue_replan
from scheduler.worker.queue import claim_one, process_one


def test_enqueue_deduplicates_and_pushes_run_after_forward(db_session: Session) -> None:
    frozen = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    set_fixed(frozen)
    try:
        enqueue_replan(db_session, "task.updated", debounce_sec=2)
        enqueue_replan(db_session, "habit.updated", debounce_sec=2)
        job = db_session.execute(select(Job)).scalar_one()
        assert job.kind == "replan"
        assert job.payload == {"trigger": "habit.updated", "released": []}
        assert job.run_after == frozen + timedelta(seconds=2)
    finally:
        reset()


def test_repeated_dedupe_survives_psycopg_prepared_statements(db_session: Session) -> None:
    """The ON CONFLICT predicate must match the index once psycopg prepares the statement."""
    for attempt in range(8):
        enqueue(db_session, "replan", {"trigger": f"burst-{attempt}"}, dedupe_key="replan")
        db_session.flush()

    job = db_session.execute(select(Job)).scalar_one()
    assert job.payload == {"trigger": "burst-7"}
    assert job.status == "queued"


def test_replan_coalescing_keeps_all_released_intervals(db_session: Session) -> None:
    enqueue_replan(
        db_session,
        "habit.skip",
        debounce_sec=1,
        released=[{"start": "2026-12-11T10:00:00+00:00", "end": "2026-12-11T10:30:00+00:00"}],
    )
    enqueue_replan(
        db_session,
        "prayer.prayed",
        debounce_sec=1,
        released=[{"start": "2026-12-11T11:00:00+00:00", "end": "2026-12-11T11:30:00+00:00"}],
    )
    job = db_session.execute(select(Job)).scalar_one()
    assert job.payload["trigger"] == "prayer.prayed"
    assert len(job.payload["released"]) == 2


def test_dedupe_never_moves_an_existing_run_time_earlier(db_session: Session) -> None:
    frozen = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    set_fixed(frozen)
    try:
        enqueue(
            db_session,
            "replan",
            {"trigger": "first"},
            run_after=frozen + timedelta(seconds=8),
            dedupe_key="replan",
        )
        enqueue(
            db_session,
            "replan",
            {"trigger": "second"},
            run_after=frozen + timedelta(seconds=2),
            dedupe_key="replan",
        )
        job = db_session.execute(select(Job)).scalar_one()
        assert job.run_after == frozen + timedelta(seconds=8)
        assert job.payload == {"trigger": "second"}
    finally:
        reset()


def test_claim_increments_attempt_and_skips_not_due_jobs(db_session: Session) -> None:
    frozen = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    set_fixed(frozen)
    try:
        enqueue(db_session, "later", run_after=frozen + timedelta(seconds=1))
        db_session.commit()
        assert claim_one(db_session) is None
        db_session.rollback()
        set_fixed(frozen + timedelta(seconds=1))
        claimed = claim_one(db_session)
        assert claimed is not None
        assert claimed.status == "running"
        assert claimed.attempts == 1
        assert claimed.started_at == frozen + timedelta(seconds=1)
    finally:
        reset()


def test_successful_handler_marks_job_done(db_engine: Engine, db_session: Session) -> None:
    factory = sessionmaker(db_engine, expire_on_commit=False)
    with factory() as session:
        enqueue(session, "ok")
        session.commit()

    def handler(session: Session, job: Job) -> None:
        assert job.status == "running"

    assert process_one({"ok": handler}, factory=factory)
    with factory() as session:
        job = session.execute(select(Job)).scalar_one()
        assert job.status == "done"
        assert job.attempts == 1
        assert job.finished_at is not None


def test_failures_retry_with_backoff_then_fail_without_message(
    db_engine: Engine, db_session: Session
) -> None:
    frozen = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    set_fixed(frozen)
    factory = sessionmaker(db_engine, expire_on_commit=False)
    try:
        with factory() as session:
            enqueue(session, "broken", max_attempts=2)
            session.commit()

        def broken(session: Session, job: Job) -> None:
            raise RuntimeError("secret token must not be stored")

        assert process_one({"broken": broken}, factory=factory)
        with factory() as session:
            job = session.execute(select(Job)).scalar_one()
            assert job.status == "queued"
            assert job.run_after == frozen + timedelta(seconds=60)
            assert job.last_error == "RuntimeError"
        set_fixed(frozen + timedelta(seconds=60))
        assert process_one({"broken": broken}, factory=factory)
        with factory() as session:
            job = session.execute(select(Job)).scalar_one()
            assert job.status == "failed"
            assert job.attempts == 2
            assert job.finished_at == frozen + timedelta(seconds=60)
            assert "secret" not in (job.last_error or "")
    finally:
        reset()


def test_two_pollers_process_distinct_jobs_once(db_engine: Engine, db_session: Session) -> None:
    factory = sessionmaker(db_engine, expire_on_commit=False)
    with factory() as session:
        enqueue(session, "once")
        enqueue(session, "once")
        session.commit()

    barrier = threading.Barrier(2)
    seen: list[Any] = []
    seen_lock = threading.Lock()

    def handler(session: Session, job: Job) -> None:
        barrier.wait(timeout=5)
        with seen_lock:
            seen.append(job.id)

    threads = [
        threading.Thread(target=process_one, args=({"once": handler},), kwargs={"factory": factory})
        for _ in range(2)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)

    assert all(not thread.is_alive() for thread in threads)
    assert len(seen) == 2
    assert len(set(seen)) == 2
    with factory() as session:
        assert session.scalar(select(Job.status).where(Job.status == "done")) == "done"
        assert session.scalar(select(Job.id).where(Job.status == "queued")) is None
