"""Test-only scenario resets (BE-26).

Routers may not import models, so the truncate-and-load logic lives here. The named
scenario modules themselves stay under ``backend/tests/fixtures/scenarios`` because
they are fixtures, not application code; the package is imported lazily, at request
time, and the route that reaches it only exists when ``APP_ENV == "test"``.
"""

from __future__ import annotations

from importlib import import_module

from sqlalchemy import text
from sqlalchemy.orm import Session

from scheduler.models import Base

#: Every scenario the Playwright seed helper may ask for.
SCENARIOS: tuple[str, ...] = (
    "empty",
    "typical_week",
    "overload_thu",
    "qada_day",
    "agent_import",
)


def load(session: Session, scenario: str) -> None:
    """Empty every table but the owner row, then load one named scenario."""
    table_names = [
        table.name for table in Base.metadata.sorted_tables if table.name != "user_account"
    ]
    quoted_names = ", ".join(f'"{name}"' for name in table_names)
    session.execute(text(f"TRUNCATE TABLE {quoted_names} RESTART IDENTITY CASCADE"))
    module = import_module(f"tests.fixtures.scenarios.{scenario}")
    module.load(session)
    session.flush()
