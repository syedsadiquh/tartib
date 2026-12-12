"""BE-06 inverse action registration, ownership, expiry and replan behavior."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.models import Job, UndoAction
from scheduler.seed.seeder import seed
from scheduler.services import undo as undo_service
from scheduler.services.actor import ActorContext
from scheduler.services.undo import UndoError, apply, register


def test_registered_inverse_runs_once_and_queues_a_replan(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(db_session)
    calls: list[dict[str, object]] = []

    def inverse(actor: ActorContext, session: Session, args: dict[str, object]) -> None:
        calls.append({"actor": actor.actor, **args})

    monkeypatch.setitem(undo_service.INVERSE_HANDLERS, "test.restore", inverse)
    actor = ActorContext("user")
    action = register(
        actor,
        db_session,
        "task_progress",
        {"service": "test.restore", "args": {"id": "42"}},
        "Undo progress",
    )

    apply(actor, db_session, action.token)

    assert calls == [{"actor": "user", "id": "42"}]
    stored = db_session.get(UndoAction, action.token)
    assert stored is not None
    assert stored.used_at is not None
    jobs = db_session.scalars(select(Job)).all()
    assert len(jobs) == 1
    assert jobs[0].kind == "replan"
    assert jobs[0].payload == {"trigger": "undo:task_progress", "released": []}
    with pytest.raises(UndoError, match="already been used"):
        apply(actor, db_session, action.token)


def test_undo_requires_the_original_actor(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(
        undo_service.INVERSE_HANDLERS,
        "test.noop",
        lambda _actor, _session, _args: None,
    )
    action = register(
        ActorContext("user"), db_session, "test", {"service": "test.noop"}, "Undo test"
    )

    with pytest.raises(UndoError, match="original actor"):
        apply(ActorContext("agent:one"), db_session, action.token)

    stored = db_session.get(UndoAction, action.token)
    assert stored is not None
    assert stored.used_at is None


def test_expired_undo_returns_gone(db_session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(
        undo_service.INVERSE_HANDLERS,
        "test.noop",
        lambda _actor, _session, _args: None,
    )
    action = register(
        ActorContext("user"), db_session, "test", {"service": "test.noop"}, "Undo test"
    )
    stored = db_session.get(UndoAction, action.token)
    assert stored is not None
    stored.expires_at = now() - timedelta(seconds=1)
    db_session.flush()

    with pytest.raises(UndoError) as error:
        apply(ActorContext("user"), db_session, action.token)

    assert error.value.code == "UNDO_EXPIRED"
    assert error.value.status == 410


def test_register_requires_a_trusted_handler(db_session: Session) -> None:
    with pytest.raises(ValueError, match="registered handler"):
        register(
            ActorContext("user"),
            db_session,
            "task_progress",
            {"service": "tasks.not_a_real_inverse"},
            "Undo progress",
        )


def test_register_mints_the_documented_token_and_expiry(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(
        undo_service.INVERSE_HANDLERS,
        "test.noop",
        lambda _actor, _session, _args: None,
    )
    before = now()
    monkeypatch.setattr(undo_service, "now", lambda: before)
    action = register(
        ActorContext("user"), db_session, "test", {"service": "test.noop"}, "Undo test"
    )

    assert len(action.token) == 22
    assert action.expires_at == before + timedelta(seconds=15)
    stored = db_session.get(UndoAction, action.token)
    assert stored is not None
    assert stored.label == action.label
    assert stored.expires_at == action.expires_at
