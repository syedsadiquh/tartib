"""`scheduler-cli seed` runs the seeder and prints its summary (DB-02)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pytest

import scheduler.db as db
import scheduler.seed.seeder as seeder
from scheduler import cli
from scheduler.seed.seeder import SeedSummary


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([]) == 0
    assert "seed" in capsys.readouterr().out


def test_seed_command_prints_the_summary(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    summary = SeedSummary(
        owner_email="owner@example.test",
        owner_created=False,
        inserted_settings=0,
        existing_settings=14,
        inserted_vocab=2,
        existing_vocab=13,
    )

    @contextmanager
    def _scope() -> Iterator[None]:
        yield None

    monkeypatch.setattr(db, "session_scope", _scope)
    monkeypatch.setattr(seeder, "seed", lambda session: summary)

    assert cli.main(["seed"]) == 0
    out = capsys.readouterr().out
    assert "owner: owner@example.test (already present)" in out
    assert "settings: 0 inserted, 14 existing" in out
    assert "vocab: 2 inserted, 13 existing" in out
