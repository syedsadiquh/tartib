"""Ordinary work and habit data for Today/Week acceptance flows."""

from datetime import timedelta

from sqlalchemy.orm import Session

from scheduler.clock import now

from . import add_habit, add_task, reset_and_seed


def load(session: Session) -> None:
    reset_and_seed(session)
    add_task(session, "Review the weekly plan", estimate=30)
    add_task(session, "Study system design", estimate=90, priority="high", subject="sys_design")
    add_task(
        session,
        "Prepare for Friday",
        estimate=60,
        deadline=now() + timedelta(days=4),
        subject="personal",
    )
    add_habit(session)
