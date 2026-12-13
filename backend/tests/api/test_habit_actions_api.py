"""BE-11 habit log, skip, skip-preview, streaks and reactivate (A6, A7)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
from scheduler import clock
from scheduler.api.app import create_app
from scheduler.api.deps import get_actor
from scheduler.clock import now
from scheduler.models import OWNER_ID, Activity, Calendar, DayOverride, Habit, HabitOccurrence
from scheduler.seed.defaults import DEFAULT_TIMEZONE
from scheduler.seed.seeder import seed
from scheduler.services.actor import ActorContext

TZ = ZoneInfo(DEFAULT_TIMEZONE)


@pytest.fixture()
def client(db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    seed(db_session)
    db_session.commit()
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    app.dependency_overrides[get_actor] = lambda: ActorContext("user")
    with TestClient(app) as test_client:
        yield test_client


def _today():
    return now().astimezone(TZ).date()


def _create(client: TestClient, **payload) -> dict:
    body = {"name": "Qur'an", "weekdays": [1, 2, 3, 4, 5, 6, 7], "ideal_min": 30, **payload}
    response = client.post("/api/v1/habits", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _seed_occurrences(db_engine, habit_id: str, days: list[tuple[int, str]]) -> None:
    """Write occurrence rows directly: (offset from today, state)."""
    with sessionmaker(db_engine)() as session:
        session.add_all(
            [
                HabitOccurrence(
                    habit_id=UUID(habit_id),
                    date=_today() + timedelta(days=offset),
                    state=state,
                    planned_min=30,
                    actual_min=30 if state == "done" else 0,
                )
                for offset, state in days
            ]
        )
        session.commit()


def _habit(db_engine, habit_id: str) -> Habit:
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit_id))
        assert row is not None
        return row


def _occurrences(db_engine, habit_id: str) -> dict[str, str]:
    with sessionmaker(db_engine)() as session:
        rows = session.scalars(
            select(HabitOccurrence).where(HabitOccurrence.habit_id == UUID(habit_id))
        ).all()
        return {row.date.isoformat(): row.state for row in rows}


def test_log_tick_extends_the_streak_and_clears_skips(client: TestClient, db_engine) -> None:
    habit = _create(client)
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.streak_current = 5
        row.streak_best = 9
        row.consecutive_skips = 2
        session.commit()

    response = client.post(f"/api/v1/habits/{habit['id']}/log", json={"done": True})
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["occurrence"]["state"] == "done"
    assert body["occurrence"]["actual_min"] == 30
    assert body["habit"]["streak_current"] == 6
    assert body["habit"]["streak_best"] == 9
    assert body["habit"]["consecutive_skips"] == 0
    assert body["habit"]["skip_warning"] is False
    assert body["undo"]["token"]

    undone = client.post(f"/api/v1/undo/{body['undo']['token']}")
    assert undone.status_code == 200, undone.text
    reverted = client.get(f"/api/v1/habits/{habit['id']}").json()
    assert reverted["streak_current"] == 5
    assert reverted["consecutive_skips"] == 2
    assert _occurrences(db_engine, habit["id"]) == {}


def test_partial_minutes_keep_the_occurrence_scheduled(client: TestClient, db_engine) -> None:
    habit = _create(client, ideal_min=60, min_min=45)

    partial = client.post(f"/api/v1/habits/{habit['id']}/log", json={"minutes": 20})
    assert partial.status_code == 200, partial.text
    assert partial.json()["occurrence"]["actual_min"] == 20
    assert partial.json()["occurrence"]["state"] == "scheduled"
    assert partial.json()["habit"]["streak_current"] == 0

    topping_up = client.post(f"/api/v1/habits/{habit['id']}/log", json={"minutes": 30})
    assert topping_up.status_code == 200, topping_up.text
    assert topping_up.json()["occurrence"]["actual_min"] == 50
    assert topping_up.json()["occurrence"]["state"] == "done"
    assert topping_up.json()["habit"]["streak_current"] == 1


def test_log_rejects_empty_future_and_ended(client: TestClient) -> None:
    habit = _create(client, weekdays=[_today().isoweekday()])

    empty = client.post(f"/api/v1/habits/{habit['id']}/log", json={})
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "EMPTY_LOG"

    future = client.post(
        f"/api/v1/habits/{habit['id']}/log",
        json={"done": True, "date": (_today() + timedelta(days=1)).isoformat()},
    )
    assert future.status_code == 422
    assert future.json()["error"]["code"] == "FUTURE_DATE"


def test_log_is_rejected_once_the_habit_ended(client: TestClient, db_engine) -> None:
    habit = _create(client)
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.state = "ended"
        row.ended_at = now()
        session.commit()

    blocked = client.post(f"/api/v1/habits/{habit['id']}/log", json={"done": True})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "HABIT_ENDED"


def test_a6_third_skipped_week_ends_the_habit_and_keeps_history(
    client: TestClient, db_engine
) -> None:
    """A6: a weekly habit skipped three weeks running ends, with its history intact."""
    weekday = _today().isoweekday()
    habit = _create(client, name="Friday halaqa", weekdays=[weekday], ideal_min=60)
    _seed_occurrences(
        db_engine,
        habit["id"],
        [(-21, "skipped"), (-14, "skipped"), (-7, "done")],
    )
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.consecutive_skips = 2
        row.streak_current = 14
        row.streak_best = 14
        session.commit()

    third = client.post(f"/api/v1/habits/{habit['id']}/skip", json={"scope": "today"})
    assert third.status_code == 200, third.text
    body = third.json()

    assert body["skipped"] == [_today().isoformat()]
    assert body["habit"]["state"] == "ended"
    assert body["habit"]["streak_current"] == 0
    assert body["habit"]["streak_best"] == 14
    assert body["habit"]["consecutive_skips"] == 3
    assert "this will end your 14-day streak" in body["consequence"]

    history = _occurrences(db_engine, habit["id"])
    assert history[(_today() - timedelta(days=7)).isoformat()] == "done"
    assert history[(_today() - timedelta(days=14)).isoformat()] == "skipped"
    assert history[_today().isoformat()] == "skipped"

    row = _habit(db_engine, habit["id"])
    assert row.ended_at is not None


def test_a7_skip_until_stops_marking_once_the_streak_ends(client: TestClient, db_engine) -> None:
    """A7: a daily habit's skip span ends the streak on the third date and marks nothing after."""
    habit = _create(client, name="Dhikr", ideal_min=15, min_min=15)
    until = _today() + timedelta(days=6)

    response = client.post(
        f"/api/v1/habits/{habit['id']}/skip",
        json={"scope": "until", "until": until.isoformat()},
    )
    assert response.status_code == 200, response.text
    body = response.json()

    expected = [(_today() + timedelta(days=offset)).isoformat() for offset in range(3)]
    assert body["skipped"] == expected
    assert body["habit"]["state"] == "ended"
    assert body["habit"]["consecutive_skips"] == 3
    assert body["habit"]["streak_current"] == 0

    marked = _occurrences(db_engine, habit["id"])
    assert sorted(marked) == expected
    with sessionmaker(db_engine)() as session:
        batch = session.scalar(
            select(HabitOccurrence.skip_batch_id).where(
                HabitOccurrence.habit_id == UUID(habit["id"]),
                HabitOccurrence.date == _today(),
            )
        )
        assert batch is not None


def test_skip_until_undo_restores_the_streak(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Reading", ideal_min=20, min_min=20)
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.streak_current = 11
        row.streak_best = 11
        session.commit()

    skipped = client.post(
        f"/api/v1/habits/{habit['id']}/skip",
        json={"scope": "until", "until": (_today() + timedelta(days=2)).isoformat()},
    )
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["habit"]["streak_current"] == 0
    assert skipped.json()["habit"]["state"] == "ended"

    undone = client.post(f"/api/v1/undo/{skipped.json()['undo']['token']}")
    assert undone.status_code == 200, undone.text

    restored = client.get(f"/api/v1/habits/{habit['id']}").json()
    assert restored["state"] == "active"
    assert restored["streak_current"] == 11
    assert restored["consecutive_skips"] == 0
    assert restored["ended_at"] is None
    assert _occurrences(db_engine, habit["id"]) == {}


def test_skip_preview_states_the_exact_consequence(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Qur'an")
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.streak_current = 14
        session.commit()

    until = _today() + timedelta(days=3)
    preview = client.get(
        f"/api/v1/habits/{habit['id']}/skip-preview", params={"until": until.isoformat()}
    )
    assert preview.status_code == 200, preview.text
    body = preview.json()

    ends_on = _today() + timedelta(days=2)
    assert body["occurrences_in_span"] == 4
    assert body["will_end_streak"] is True
    assert body["ends_on"] == ends_on.isoformat()
    assert body["streak_now"] == 14
    assert body["until"] == until.isoformat()
    assert body["message"] == (
        f"4 occurrences fall in this span — this will end your 14-day streak on "
        f"{ends_on.strftime('%a %d')}."
    )


def test_skip_preview_today_only_and_holding_streak(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Walk")
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.streak_current = 4
        row.consecutive_skips = 1
        session.commit()

    body = client.get(f"/api/v1/habits/{habit['id']}/skip-preview").json()

    assert body["until"] == _today().isoformat()
    assert body["occurrences_in_span"] == 1
    assert body["will_end_streak"] is False
    assert body["ends_on"] is None
    assert body["message"] == (
        "1 occurrence falls in this span — your 4-day streak holds (2/3 skips counted)."
    )
    # Nothing was written by a preview.
    assert _occurrences(db_engine, habit["id"]) == {}


def test_skip_preview_reports_freed_blocks(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Arabic", ideal_min=45)
    _seed_occurrences(db_engine, habit["id"], [(0, "scheduled")])

    with sessionmaker(db_engine)() as session:
        from scheduler.models import Calendar, HabitOccurrence, Placement

        calendar = Calendar(
            user_id=OWNER_ID,
            google_calendar_id="primary",
            summary="Primary",
            color="#039BE5",
            access_role="owner",
            writable=True,
        )
        session.add(calendar)
        session.flush()
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.calendar_id = calendar.id
        occurrence = session.scalar(
            select(HabitOccurrence).where(
                HabitOccurrence.habit_id == row.id,
                HabitOccurrence.date == _today(),
            )
        )
        assert occurrence is not None

        # A block the owner placed at 18:30 IST; the preview must report it in that zone,
        # not in the session zone Postgres reads it back in.
        start = datetime.combine(_today(), time(18, 30), tzinfo=TZ)
        session.add(
            Placement(
                user_id=OWNER_ID,
                ref_type="habit",
                ref_id=occurrence.id,
                kind="habit",
                local_date=_today(),
                start_at=start,
                end_at=start + timedelta(minutes=45),
                calendar_id=calendar.id,
                pinned=False,
                owner="engine",
                status="active",
                created_by="engine",
                updated_by="engine",
            )
        )
        session.commit()

    body = client.get(f"/api/v1/habits/{habit['id']}/skip-preview").json()

    assert len(body["frees"]) == 1
    assert body["frees"][0]["end"] > body["frees"][0]["start"]
    # The DTO itself carries the owner's clock, so the UI needs no conversion of its own.
    assert body["frees"][0]["start"].endswith("+05:30")
    assert body["frees"][0]["start"].startswith(f"{_today().isoformat()}T18:30")
    assert body["message"].endswith("Frees 18:30–19:15 today.")


def test_skip_preview_names_task_enabled_by_freed_time(client: TestClient, db_engine) -> None:
    day = _today()
    clock.set_fixed(datetime.combine(day, time(12), tzinfo=TZ))
    try:
        habit = _create(
            client,
            name="Reading",
            weekdays=[day.isoweekday()],
            ideal_min=60,
            min_min=60,
            not_before="21:00",
            not_after="22:00",
            ideal_time="21:00",
        )
        calendar = Calendar(
            user_id=OWNER_ID,
            google_calendar_id="payoff-calendar",
            summary="Tartib",
            color="#1d76db",
            access_role="owner",
            writable=True,
        )
        with sessionmaker(db_engine)() as session:
            session.add(calendar)
            session.flush()
            session.add(
                DayOverride(
                    user_id=OWNER_ID,
                    date=day,
                    earliest_block=time(21),
                    latest_block_end=time(22),
                    reason="test window",
                    created_by="user",
                )
            )
            session.commit()
            calendar_id = str(calendar.id)

        task = client.post(
            "/api/v1/tasks",
            json={
                "title": "Review notes",
                "est_min": 30,
                "priority_key": "high",
                "calendar_id": calendar_id,
                "deadline": datetime.combine(day, time(22), tzinfo=TZ).isoformat(),
            },
        )
        assert task.status_code == 201, task.text

        preview = client.get(f"/api/v1/habits/{habit['id']}/skip-preview")
        assert preview.status_code == 200, preview.text
        assert "→ Review notes can start today." in preview.json()["message"]

        skipped = client.post(f"/api/v1/habits/{habit['id']}/skip", json={"scope": "today"})
        assert skipped.status_code == 200, skipped.text
        assert "→ Review notes can start today." in skipped.json()["consequence"]
    finally:
        clock.reset()


def test_reactivate_starts_a_fresh_streak_and_keeps_history(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Qur'an")
    _seed_occurrences(db_engine, habit["id"], [(-2, "done"), (-1, "skipped")])
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.state = "ended"
        row.ended_at = now()
        row.streak_current = 0
        row.streak_best = 21
        row.consecutive_skips = 3
        session.commit()

    response = client.post(f"/api/v1/habits/{habit['id']}/reactivate", json={"start": "tomorrow"})
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["state"] == "active"
    assert body["streak_current"] == 0
    assert body["streak_best"] == 21
    assert body["consecutive_skips"] == 0
    assert body["ended_at"] is None
    assert body["active_from"] == (_today() + timedelta(days=1)).isoformat()

    history = _occurrences(db_engine, habit["id"])
    assert history[(_today() - timedelta(days=2)).isoformat()] == "done"
    assert history[(_today() - timedelta(days=1)).isoformat()] == "skipped"

    with sessionmaker(db_engine)() as session:
        rows = session.execute(
            select(Activity.kind, Activity.data).where(
                Activity.entity_type == "habit", Activity.entity_id == UUID(habit["id"])
            )
        ).all()
        kinds = [kind for kind, _data in rows]
        assert "reactivated" in kinds
        data = next(data for kind, data in rows if kind == "reactivated")
        assert "ended_at" in data


def test_reactivate_rejects_an_active_habit(client: TestClient) -> None:
    habit = _create(client, name="Walk")

    response = client.post(f"/api/v1/habits/{habit['id']}/reactivate", json={"start": "today"})

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "NOT_ENDED"


def test_skip_rejects_an_ended_habit_and_empty_spans(client: TestClient, db_engine) -> None:
    habit = _create(client, name="Walk")
    with sessionmaker(db_engine)() as session:
        row = session.get(Habit, UUID(habit["id"]))
        assert row is not None
        row.state = "ended"
        row.ended_at = now()
        session.commit()

    ended = client.post(f"/api/v1/habits/{habit['id']}/skip", json={"scope": "today"})
    assert ended.status_code == 409
    assert ended.json()["error"]["code"] == "HABIT_ENDED"

    other = _create(client, name="Dhikr")
    client.post(f"/api/v1/habits/{other['id']}/skip", json={"scope": "today"})
    again = client.post(f"/api/v1/habits/{other['id']}/skip", json={"scope": "today"})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "NOTHING_TO_SKIP"


def test_skip_until_requires_and_validates_the_span(client: TestClient) -> None:
    habit = _create(client, name="Walk")

    missing = client.post(f"/api/v1/habits/{habit['id']}/skip", json={"scope": "until"})
    assert missing.status_code == 400

    past = client.post(
        f"/api/v1/habits/{habit['id']}/skip",
        json={"scope": "until", "until": (_today() - timedelta(days=1)).isoformat()},
    )
    assert past.status_code == 422
    assert past.json()["error"]["code"] == "PAST_UNTIL"

    preview_past = client.get(
        f"/api/v1/habits/{habit['id']}/skip-preview",
        params={"until": (_today() - timedelta(days=1)).isoformat()},
    )
    assert preview_past.status_code == 422
    assert preview_past.json()["error"]["code"] == "PAST_UNTIL"


def test_swagger_documents_the_habit_actions(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()

    log = schema["paths"]["/api/v1/habits/{habit_id}/log"]["post"]
    assert log["summary"] == "Log a habit"
    assert "409" in log["responses"]
    preview = schema["paths"]["/api/v1/habits/{habit_id}/skip-preview"]["get"]
    assert preview["summary"] == "Preview a skip"
    assert {"will_end_streak", "ends_on", "frees", "message"} <= set(
        schema["components"]["schemas"]["HabitSkipPreviewOut"]["properties"]
    )
    assert schema["paths"]["/api/v1/habits/{habit_id}/skip"]["post"]["summary"] == "Skip a habit"
    assert (
        schema["paths"]["/api/v1/habits/{habit_id}/reactivate"]["post"]["summary"]
        == "Reactivate an ended habit"
    )
