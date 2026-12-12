"""BE-17 Today and Week response and query-budget coverage."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext


@pytest.fixture()
def client(
    db_engine: Engine, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def test_today_and_week_contract_and_eight_query_budget(
    client: TestClient, db_engine: Engine
) -> None:
    statements: list[str] = []

    def count_query(_conn, _cursor, statement, _parameters, _context, _executemany) -> None:
        if statement.lstrip().upper().startswith(("SELECT", "WITH")):
            statements.append(statement)

    event.listen(db_engine, "before_cursor_execute", count_query)
    try:
        today = client.get("/api/v1/today")
    finally:
        event.remove(db_engine, "before_cursor_execute", count_query)
    assert today.status_code == 200, today.text
    body = today.json()
    assert set(body) == {
        "date",
        "now",
        "stats",
        "current_block",
        "next_prayer",
        "timeline",
        "habits_today",
        "engine_notices",
        "up_next",
        "plan",
        "flags_count",
        "proposals",
    }
    assert body["date"]
    assert body["timeline"] == sorted(
        body["timeline"], key=lambda block: (block["start"], block["end"], block["id"])
    )
    assert len(statements) <= 8

    statements.clear()
    event.listen(db_engine, "before_cursor_execute", count_query)
    start = date(2026, 12, 7)
    try:
        week = client.get("/api/v1/week", params={"from": start.isoformat(), "proposals": "true"})
    finally:
        event.remove(db_engine, "before_cursor_execute", count_query)
    assert week.status_code == 200, week.text
    week_body = week.json()
    assert [item["date"] for item in week_body["days"]] == [
        date.fromordinal(start.toordinal() + offset).isoformat() for offset in range(7)
    ]
    assert week_body["total_planned_min"] == sum(day["planned_min"] for day in week_body["days"])
    assert week_body["proposals"] == []
    assert len(statements) <= 8
