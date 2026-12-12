"""Pending prayer qada plus normal planning data."""

from sqlalchemy.orm import Session

from . import add_habit, add_qada, add_task, reset_and_seed


def load(session: Session) -> None:
    reset_and_seed(session)
    add_qada(session)
    add_task(session, "Read Qur'an", estimate=45, subject="personal")
    add_habit(session, "Arabic revision")
