"""Defaults only: a newly configured owner with no schedule data."""

from sqlalchemy.orm import Session

from . import reset_and_seed


def load(session: Session) -> None:
    reset_and_seed(session)
