"""Seeding is idempotent and never overwrites an edit (DB-02).

Runs against the real migrated test database (``tests/conftest.py``), so these tests
also prove the ``ON CONFLICT`` targets match the constraints the migration created.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

import scheduler.seed.seeder as seeder
from scheduler.models import OWNER_ID, AppSetting, UserAccount, VocabItem
from scheduler.seed import defaults as D
from scheduler.seed.seeder import SeedSummary, seed
from scheduler.services.settings_models import SECTION_MODELS


def _count(session: Session, model: type[AppSetting | VocabItem | UserAccount]) -> int:
    return int(session.execute(select(func.count()).select_from(model)).scalar_one())


def test_first_seed_writes_every_section_and_vocab_row(db_session: Session) -> None:
    summary = seed(db_session, email="owner@example.test")
    db_session.commit()

    assert summary.inserted_settings == len(SECTION_MODELS)
    assert summary.existing_settings == 0
    assert summary.inserted_vocab == len(D.VOCAB_SEED)
    assert summary.existing_vocab == 0
    assert _count(db_session, AppSetting) == len(SECTION_MODELS)
    assert _count(db_session, VocabItem) == len(D.VOCAB_SEED)


def test_seeding_twice_inserts_nothing_and_keeps_the_counts(db_session: Session) -> None:
    seed(db_session, email="owner@example.test")
    db_session.commit()
    before = (_count(db_session, AppSetting), _count(db_session, VocabItem))

    second = seed(db_session, email="owner@example.test")
    db_session.commit()

    assert (second.inserted_settings, second.inserted_vocab) == (0, 0)
    assert (second.existing_settings, second.existing_vocab) == (
        len(SECTION_MODELS),
        len(D.VOCAB_SEED),
    )
    assert (_count(db_session, AppSetting), _count(db_session, VocabItem)) == before


def test_an_edit_survives_reseeding(db_session: Session) -> None:
    seed(db_session, email="owner@example.test")
    db_session.commit()

    row = db_session.get(AppSetting, (OWNER_ID, "general"))
    assert row is not None
    row.data = {**row.data, "timezone": "Europe/London"}
    row.version = 2
    row.updated_by = "user"
    db_session.commit()

    seed(db_session, email="owner@example.test")
    db_session.commit()
    db_session.expire_all()

    row = db_session.get(AppSetting, (OWNER_ID, "general"))
    assert row is not None
    assert row.data["timezone"] == "Europe/London"
    assert row.version == 2
    assert row.updated_by == "user"


def test_seeded_rows_validate_through_their_models(db_session: Session) -> None:
    seed(db_session, email="owner@example.test")
    db_session.commit()

    for section, model in SECTION_MODELS.items():
        row = db_session.get(AppSetting, (OWNER_ID, section))
        assert row is not None, section
        assert model.model_validate(row.data) == model(), section


def test_owner_row_is_created_with_the_fixed_id(db_session: Session) -> None:
    db_session.execute(delete(UserAccount))  # the fixture's placeholder owner
    db_session.commit()

    summary = seed(db_session, email="owner@example.test")
    db_session.commit()

    owner = db_session.get(UserAccount, OWNER_ID)
    assert owner is not None
    assert owner.email == "owner@example.test"
    assert owner.display_name == D.OWNER_DISPLAY_NAME
    assert summary.owner_created is True
    assert summary.owner_email == "owner@example.test"


def test_an_existing_owner_row_is_never_rewritten(db_session: Session) -> None:
    db_session.execute(delete(UserAccount))  # the fixture's placeholder owner
    db_session.commit()
    seed(db_session, email="first@example.test")
    db_session.commit()

    summary = seed(db_session, email="second@example.test")
    db_session.commit()

    owner = db_session.get(UserAccount, OWNER_ID)
    assert owner is not None
    assert owner.email == "first@example.test"
    assert summary.owner_created is False
    # The summary reports what the database holds, not what was requested.
    assert summary.owner_email == "first@example.test"


def test_a_blank_owner_email_falls_back_in_dev(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Env:
        OWNER_EMAIL = ""

    monkeypatch.setattr(seeder, "get_env", lambda: _Env())
    db_session.execute(delete(UserAccount))
    db_session.commit()

    summary = seed(db_session)
    db_session.commit()

    assert summary.owner_email == D.DEV_OWNER_EMAIL
    owner = db_session.get(UserAccount, OWNER_ID)
    assert owner is not None
    assert owner.email == D.DEV_OWNER_EMAIL


def test_vocab_rows_carry_their_meta(db_session: Session) -> None:
    seed(db_session, email="owner@example.test")
    db_session.commit()

    items = {
        (item.kind, item.key): item for item in db_session.execute(select(VocabItem)).scalars()
    }
    assert len(items) == len(D.VOCAB_SEED)
    assert {kind for kind, _ in items} == {"subject", "priority", "effort", "split_mode"}

    assert items[("priority", "high")].meta["rank"] == 3
    assert items[("effort", "high")].meta["office_hours_allowed"] is False
    cybersec = items[("subject", "cybersec")]
    assert cybersec.meta["default_calendar"] == "Learnings"
    assert "portswigger" in cybersec.meta["keywords"]
    assert cybersec.enabled is True


def test_a_deleted_setting_section_is_restored(db_session: Session) -> None:
    """Rule 8: the seeder only fills gaps — a missing row comes back, an edit stays."""
    seed(db_session, email="owner@example.test")
    db_session.commit()

    db_session.execute(
        delete(AppSetting).where(AppSetting.user_id == OWNER_ID, AppSetting.section == "monitoring")
    )
    db_session.commit()

    summary = seed(db_session, email="owner@example.test")
    db_session.commit()

    assert summary.inserted_settings == 1
    assert db_session.get(AppSetting, (OWNER_ID, "monitoring")) is not None


def test_summary_lines_report_both_sides() -> None:
    summary = SeedSummary(
        owner_email="owner@example.test",
        owner_created=True,
        inserted_settings=14,
        existing_settings=0,
        inserted_vocab=15,
        existing_vocab=0,
    )
    assert summary.lines() == [
        "owner: owner@example.test (created)",
        "settings: 14 inserted, 0 existing",
        "vocab: 15 inserted, 0 existing",
    ]


def test_seed_on_startup_commits_its_own_transaction(
    db_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The API lifespan path opens its own scope; the test binds it to the test DB."""

    @contextmanager
    def _scope() -> Iterator[Session]:
        session = Session(db_engine)
        try:
            yield session
            session.commit()
        finally:
            session.close()

    monkeypatch.setattr(seeder, "session_scope", _scope)

    summary = seeder.seed_on_startup()

    assert summary.inserted_settings == len(SECTION_MODELS)
    with Session(db_engine) as check:
        assert _count(check, AppSetting) == len(SECTION_MODELS)
