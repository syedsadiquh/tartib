"""High task load with deadlines to exercise overload and decision views."""

from datetime import timedelta

from sqlalchemy.orm import Session

from scheduler.clock import now

from . import add_habit, add_task, reset_and_seed


def load(session: Session) -> None:
    reset_and_seed(session)
    deadline = now() + timedelta(days=1)
    for title, estimate, priority in (
        ("Finish design review", 180, "high"),
        ("Prepare project notes", 120, "high"),
        ("Review pull requests", 90, "medium"),
        ("Pay household bills", 45, "low"),
    ):
        add_task(session, title, estimate=estimate, priority=priority, deadline=deadline)
    add_habit(session, "Exercise")
