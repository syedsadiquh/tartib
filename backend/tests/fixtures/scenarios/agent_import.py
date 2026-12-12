"""Captured and imported tasks for agent proposal and task-list flows."""

from sqlalchemy.orm import Session

from . import add_task, reset_and_seed


def load(session: Session) -> None:
    reset_and_seed(session)
    add_task(session, "Imported: compare two papers", estimate=60, source="agent")
    add_task(session, "Imported: outline the report", estimate=90, source="bulk")
    add_task(session, "Untriaged imported item", estimate=None, state="inbox", source="agent")
