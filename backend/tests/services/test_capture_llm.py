"""IN-12: what the capture service asks the model for, and when it refuses to ask."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import scheduler.services.capture.llm_parse as llm_parse
from scheduler.integrations.llm import ChatReply
from scheduler.models import OWNER_ID, AppSetting
from scheduler.schemas.settings import SettingsPatchIn
from scheduler.seed.seeder import seed
from scheduler.services import secrets, settings_admin
from scheduler.services.actor import ActorContext

TODAY = date(2026, 12, 14)


class RecordingClient:
    """Stands in for the HTTP client and keeps the prompt it was handed."""

    def __init__(self, payload: dict | None = None) -> None:
        self.payload = payload or {"rows": []}
        self.system = ""
        self.user = ""

    def chat_json(self, *, system: str, user: str) -> ChatReply:
        self.system = system
        self.user = user
        return ChatReply(payload=self.payload, prompt_tokens=1, completion_tokens=1)


@pytest.fixture()
def session(db_session: Session) -> Iterator[Session]:
    seed(db_session)
    db_session.commit()
    yield db_session


def _enable_llm(session: Session) -> None:
    version = session.scalar(
        select(AppSetting.version).where(
            AppSetting.user_id == OWNER_ID, AppSetting.section == "llm"
        )
    )
    settings_admin.patch(
        ActorContext("user"),
        session,
        "llm",
        SettingsPatchIn(data={"enabled": True}, version=int(version or 0)),
    )
    session.commit()


def test_a_disabled_model_is_never_asked(session: Session, monkeypatch) -> None:
    client = RecordingClient()

    result = llm_parse.parse_tasks(session, text="read a chapter", today=TODAY, client=client)

    assert (result.used, result.rows) == (False, [])
    assert result.error == "llm is disabled"
    assert client.system == ""


def test_no_stored_key_is_reported_not_raised(session: Session, monkeypatch) -> None:
    _enable_llm(session)
    monkeypatch.setattr(secrets, "get", lambda _session, _name: None)

    result = llm_parse.parse_tasks(session, text="x", today=TODAY)

    assert result.used is False
    assert "API key" in (result.error or "")


def test_the_prompt_pins_today_timezone_and_only_allowed_keys(
    session: Session, monkeypatch
) -> None:
    _enable_llm(session)
    monkeypatch.setattr(secrets, "get", lambda _session, _name: "key-1")
    client = RecordingClient({"rows": [{"title": "Review notes"}]})

    result = llm_parse.parse_tasks(
        session, text="review notes tomorrow", today=TODAY, client=client
    )

    assert result.used is True
    assert result.rows == [{"title": "Review notes"}]
    assert "2026-12-14" in client.system
    assert "Asia/Kolkata" in client.system
    assert "Allowed priority keys:" in client.system
    assert client.user == "review notes tomorrow"


def test_rows_that_are_not_objects_are_dropped(session: Session, monkeypatch) -> None:
    _enable_llm(session)
    monkeypatch.setattr(secrets, "get", lambda _session, _name: "key-1")
    client = RecordingClient({"rows": [{"title": "Good"}, "not a row", 7]})

    result = llm_parse.parse_tasks(session, text="x", today=TODAY, client=client)

    assert result.rows == [{"title": "Good"}]
