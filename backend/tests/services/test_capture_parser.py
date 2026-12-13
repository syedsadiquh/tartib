"""BE-22: the deterministic capture parser's table, bulk splitting and dependencies."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from sqlalchemy.orm import Session

from scheduler.models import OWNER_ID, Calendar
from scheduler.seed.seeder import seed
from scheduler.services.capture.parser import (
    ParseContext,
    build_context,
    deadline_instant,
    parse_line,
    parse_rows,
)

TODAY = date(2026, 12, 14)  # a Monday, so weekday maths is readable


@pytest.fixture()
def session(db_session: Session) -> Iterator[Session]:
    seed(db_session)
    for name, google_id in (("Learnings", "learnings"), ("Arabic", "arabic"), ("Family", "family")):
        db_session.add(
            Calendar(
                user_id=OWNER_ID,
                google_calendar_id=google_id,
                summary=name,
                color="#039be5",
                access_role="owner",
            )
        )
    db_session.commit()
    yield db_session


@pytest.fixture()
def context(session: Session) -> ParseContext:
    return build_context(session, TODAY)


def _parse(context: ParseContext, text: str):
    return parse_line(text, context=context)


#: ``text`` → the fields that the case is about. ``deadline`` is an offset in days from today.
CASES: list[tuple[str, dict[str, object]]] = [
    # duration
    ("read a chapter 30m", {"est_min": 30, "title": "read a chapter"}),
    ("read a chapter 30 min", {"est_min": 30}),
    ("2h DBMS revision", {"est_min": 120, "title": "DBMS revision"}),
    ("2 hours revision", {"est_min": 120}),
    ("1hr lab prep", {"est_min": 60}),
    ("1h 45 practice", {"est_min": 105}),
    ("1h45m practice", {"est_min": 105}),
    ("90m practice", {"est_min": 90}),
    ("1.5h practice", {"est_min": 90}),
    ("7m inbox", {"est_min": 5, "notes": "rounded"}),
    # unknown unit
    ("3 pomodoros of study", {"est_min": None, "issues": ["unknown_unit", "missing_estimate"]}),
    # priority words
    ("!! prep the lab", {"priority_key": "high"}),
    ("p1 fix the parser", {"priority_key": "high"}),
    ("urgent call home", {"priority_key": "high"}),
    ("medium tidy notes", {"priority_key": "medium"}),
    ("low read backlog", {"priority_key": "low"}),
    # deadlines
    ("write notes by today", {"deadline": 0}),
    ("write notes before tomorrow", {"deadline": 1}),
    ("write notes due next week", {"deadline": 7}),
    ("write notes due 2027-01-05", {"deadline": (date(2027, 1, 5) - TODAY).days}),
    ("write notes by friday", {"deadline": 4}),
    ("write notes by mon", {"deadline": 0}),
    # subject, its calendar and effort
    ("cyber lab report 2h", {"subject_key": "cybersec", "calendar_inferred": True}),
    ("arabic homework 20m", {"subject_key": "arabic", "calendar_inferred": True}),
    ("call home 15m", {"subject_key": "personal", "calendar_inferred": True}),
    ("tidy the desk 10m", {"subject_key": None, "calendar_id": None, "issues": ["no_calendar"]}),
    # combined, with separators to tidy
    (
        "2h DBMS revision before friday, high",
        {"est_min": 120, "priority_key": "high", "deadline": 4, "title": "DBMS revision"},
    ),
    ("practice — 30m — high", {"title": "practice", "est_min": 30, "priority_key": "high"}),
]


@pytest.mark.parametrize(("text", "expected"), CASES)
def test_the_parser_table(context: ParseContext, text: str, expected: dict[str, object]) -> None:
    draft = _parse(context, text)

    if "title" in expected:
        assert draft.title == expected["title"], draft.title
    if "est_min" in expected:
        assert draft.est_min == expected["est_min"], (draft.est_min, draft.issues)
    if "priority_key" in expected:
        assert draft.priority_key == expected["priority_key"]
    if "deadline" in expected:
        assert (draft.deadline - TODAY).days == expected["deadline"], draft.deadline
    if "subject_key" in expected:
        assert draft.subject_key == expected["subject_key"]
    if "calendar_id" in expected:
        assert draft.calendar_id == expected["calendar_id"]
    if "calendar_inferred" in expected:
        assert draft.calendar_inferred is True
        assert draft.calendar_id is not None
    if "issues" in expected:
        assert set(expected["issues"]) <= set(draft.issues), draft.issues


def test_a_missing_estimate_and_calendar_are_reported_not_guessed(context: ParseContext) -> None:
    draft = _parse(context, "read a chapter")

    assert draft.est_min is None
    assert draft.est_source is None
    assert draft.calendar_id is None
    assert draft.issues == ["no_calendar", "missing_estimate"]


def test_a_subject_default_calendar_is_the_only_calendar_used(context: ParseContext) -> None:
    draft = _parse(context, "cyber lab report 2h")

    assert draft.calendar_inferred is True
    assert draft.calendar_id == context.calendars_by_name["learnings"]
    assert draft.effort_key == "high"


def test_an_estimate_is_rounded_onto_the_slot_grid(context: ParseContext) -> None:
    grid = context.settings.block_rules.slot_granularity_min

    draft = _parse(context, "7m inbox")

    assert draft.est_min == grid
    assert draft.est_source == "parsed"


def test_a_deadline_resolves_to_the_configured_time_on_that_day(context: ParseContext) -> None:
    instant = deadline_instant(TODAY + timedelta(days=1), context.settings, context.tz)

    assert instant.date() == TODAY + timedelta(days=1)
    assert instant.strftime(
        "%H:%M"
    ) == context.settings.task_defaults.inference.deadline_time.strftime("%H:%M")


BULK = """\
W2D1 — Auth bypass | 2h | High | due Mon
- W2D2 — SSRF practice | 90m | medium
2. Read the OWASP notes
   Run the scan after W2D1
"""


def test_a_paste_splits_into_rows_and_keeps_pipe_columns(context: ParseContext) -> None:
    drafts = parse_rows(BULK, context=context)

    assert [draft.row for draft in drafts] == [1, 2, 3, 4]
    assert drafts[0].title == "W2D1 — Auth bypass"
    assert drafts[0].est_min == 120
    assert drafts[0].priority_key == "high"
    assert (drafts[0].deadline - TODAY).days == 0  # Monday, today
    assert drafts[1].est_min == 90
    assert drafts[1].priority_key == "medium"
    assert drafts[2].title == "Read the OWASP notes"


def test_a_dependency_links_to_the_row_above(context: ParseContext) -> None:
    drafts = parse_rows(BULK, context=context)

    assert drafts[3].depends_on_rows == [1]
    assert drafts[3].title == "Run the scan"


def test_a_dependency_on_a_later_row_is_left_unlinked(context: ParseContext) -> None:
    drafts = parse_rows("Run the scan after Auth bypass\nAuth bypass | 2h", context=context)

    assert drafts[0].depends_on_rows == []
    assert drafts[0].title == "Run the scan"


def test_blank_lines_and_the_four_line_mockup_sample(context: ParseContext) -> None:
    sample = (
        "Full stack — auth module | 3h | High | due Fri\n"
        "\n"
        "Portswigger SSRF labs | 2h | high\n"
        "- Read CCSP chapter 4 | 45m\n"
        "* Weekly review | 30m | low\n"
    )

    drafts = parse_rows(sample, context=context)

    assert len(drafts) == 4
    assert [draft.title for draft in drafts] == [
        "Full stack — auth module",
        "Portswigger SSRF labs",
        "Read CCSP chapter 4",
        "Weekly review",
    ]
    assert all(draft.include for draft in drafts)


def test_a_line_that_is_only_a_dependency_still_gets_a_title(context: ParseContext) -> None:
    drafts = parse_rows("Write migration\nAfter Write migration", context=context)

    assert drafts[1].title == "After Write migration"
    assert drafts[1].depends_on_rows == [1]
