"""Idempotent seeding of defaults, vocabularies and the owner row (DB-02).

Rule 8 of the build plans: defaults are seeded **once** and never consulted again.
This module therefore inserts what is missing and never touches an existing row — an
edit the owner made in Settings survives every later start.

The API calls :func:`seed_on_startup` from its lifespan (BE-01 adds the migration
check in front of it); ``scheduler-cli seed`` calls :func:`seed` and prints the same
summary.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from scheduler.config import get_env
from scheduler.db import session_scope
from scheduler.models import OWNER_ID, AppSetting, UserAccount, VocabItem
from scheduler.seed import defaults as D
from scheduler.services.settings_models import SECTION_MODELS

logger = logging.getLogger(__name__)

#: The actor recorded on a row the seeder wrote.
SEED_ACTOR = "system"


@dataclass(frozen=True)
class SeedSummary:
    """What one seeding run did; printed by the CLI, logged at startup."""

    owner_email: str
    owner_created: bool
    inserted_settings: int
    existing_settings: int
    inserted_vocab: int
    existing_vocab: int

    def lines(self) -> list[str]:
        owner = "created" if self.owner_created else "already present"
        return [
            f"owner: {self.owner_email} ({owner})",
            f"settings: {self.inserted_settings} inserted, {self.existing_settings} existing",
            f"vocab: {self.inserted_vocab} inserted, {self.existing_vocab} existing",
        ]

    def __str__(self) -> str:
        return "; ".join(self.lines())


def resolve_owner_email(email: str | None = None) -> str:
    """``OWNER_EMAIL``, or a dev placeholder when it is blank (D-44).

    ``APP_ENV=prod`` already refuses to boot without ``OWNER_EMAIL`` (config.py), so
    the fallback can only ever apply to a dev/test database.
    """
    resolved = (email or get_env().OWNER_EMAIL).strip()
    return resolved or D.DEV_OWNER_EMAIL


def seed(
    session: Session,
    *,
    email: str | None = None,
    display_name: str = D.OWNER_DISPLAY_NAME,
) -> SeedSummary:
    """Insert every missing default row; return what was inserted vs already there.

    The caller owns the transaction (``session_scope`` at startup, the CLI command).
    """
    owner_email = resolve_owner_email(email)
    owner_created, owner_email = _ensure_owner(session, owner_email, display_name)
    inserted_settings, existing_settings = _ensure_settings(session)
    inserted_vocab, existing_vocab = _ensure_vocab(session)
    session.flush()
    return SeedSummary(
        owner_email=owner_email,
        owner_created=owner_created,
        inserted_settings=inserted_settings,
        existing_settings=existing_settings,
        inserted_vocab=inserted_vocab,
        existing_vocab=existing_vocab,
    )


def seed_on_startup() -> SeedSummary:
    """Seed inside its own transaction — used by the API lifespan."""
    with session_scope() as session:
        summary = seed(session)
    logger.info("seeder: %s", summary)
    return summary


def _ensure_owner(session: Session, email: str, display_name: str) -> tuple[bool, str]:
    """Create the single owner row with the fixed ``OWNER_ID``; never update it.

    Returns ``(created, stored_email)`` — an existing row keeps its own email, so the
    summary reports what the database holds rather than what the environment asked
    for.
    """
    owner = session.get(UserAccount, OWNER_ID)
    if owner is not None:
        return False, owner.email
    session.add(
        UserAccount(id=OWNER_ID, email=email, display_name=display_name or D.OWNER_DISPLAY_NAME)
    )
    session.flush()
    return True, email


def _ensure_settings(session: Session) -> tuple[int, int]:
    """One ``app_setting`` row per section; existing rows are left exactly as they are."""
    rows: list[dict[str, Any]] = [
        {
            "user_id": OWNER_ID,
            "section": section,
            "data": model().model_dump(mode="json"),
            "updated_by": SEED_ACTOR,
        }
        for section, model in SECTION_MODELS.items()
    ]
    before = count_rows(session, AppSetting)
    statement = (
        insert(AppSetting)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["user_id", "section"])
    )
    session.execute(statement)
    inserted = count_rows(session, AppSetting) - before
    return inserted, len(rows) - inserted


def _ensure_vocab(session: Session) -> tuple[int, int]:
    """§4's vocabulary rows, keyed by ``(user_id, kind, key)``."""
    rows: list[dict[str, Any]] = [
        {
            "user_id": OWNER_ID,
            "kind": row["kind"],
            "key": row["key"],
            "label": row["label"],
            "sort": row["sort"],
            "enabled": True,
            "meta": row["meta"],
        }
        for row in D.vocab_seed_rows()
    ]
    before = count_rows(session, VocabItem)
    statement = (
        insert(VocabItem)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["user_id", "kind", "key"])
    )
    session.execute(statement)
    inserted = count_rows(session, VocabItem) - before
    return inserted, len(rows) - inserted


def count_rows(session: Session, model: type[Any]) -> int:
    """Row count helper — the seeder's own idempotency tests compare these."""
    return int(session.execute(select(func.count()).select_from(model)).scalar_one())
