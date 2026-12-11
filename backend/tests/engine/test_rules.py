"""The rule vocabulary (EN-01, 03-engine §3).

The set is closed and every code must be usable by both the engine and the UI: a
category for the log's filter chips, and a title template whose placeholders a
caller can actually pass.
"""

from __future__ import annotations

from string import Formatter

import pytest

from scheduler.engine.rules import (
    RULES,
    Category,
    RuleCode,
    category_of,
    format_title,
    is_logged,
    rule,
    title_template,
)

#: Codes the UI does not log: the normal-case placements need no explanation.
QUIET_CODES = {
    RuleCode.MEETING_FIXED,
    RuleCode.HABIT_PLACED,
    RuleCode.TASK_KEPT_SLOT,
    RuleCode.TASK_PLACED_EARLIER_DAY,
    RuleCode.TASK_DEFERRED,
}


def test_every_rule_code_has_a_category_and_a_template() -> None:
    for code in RuleCode:
        entry = rule(code)
        assert entry.code is code
        assert isinstance(entry.category, Category)
        assert isinstance(title_template(code), str)


def test_the_transcription_covers_every_code_exactly_once() -> None:
    assert set(RULES) == set(RuleCode)
    assert len(RULES) == len(RuleCode) == 38


def test_only_the_five_quiet_codes_are_unlogged() -> None:
    assert {code for code in RuleCode if not is_logged(code)} == QUIET_CODES


def test_templates_only_use_fields_the_engine_can_supply() -> None:
    """Every placeholder is a plain name, so a caller can pass it as a kwarg."""
    for code in RuleCode:
        names = [
            field for _, field, _, _ in Formatter().parse(title_template(code)) if field is not None
        ]
        assert all(name.isidentifier() for name in names), (code, names)
        if names:
            formatted = format_title(code, **dict.fromkeys(names, "x"))
            assert "{" not in formatted


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        (RuleCode.PRAYER_SHIFTED, Category.PRAYER),
        (RuleCode.PRAYER_QADA_CAP, Category.FLAG),
        (RuleCode.HABIT_HELD_AT_FLOOR, Category.HELD),
        (RuleCode.HABIT_SHRUNK_FOR_TASK, Category.SHRINK),
        (RuleCode.PRAYER_PRAYED_RELEASED, Category.RELEASE),
        (RuleCode.PINNED_LEFT_ALONE, Category.HELD),
        (RuleCode.PRECLEAN_NO_LONGER_FITS, Category.PLACEMENT),
        (RuleCode.FREED_REFILLED_FLAGGED_FIRST, Category.RELEASE),
    ],
)
def test_categories_follow_the_spec(code: RuleCode, expected: Category) -> None:
    assert category_of(code) is expected


def test_a_template_formats_like_the_ui_shows_it() -> None:
    assert (
        format_title(RuleCode.PRAYER_SHIFTED, prayer="fajr", **{"from": "13:00", "to": "13:30"})
        == "fajr moved 13:00 → 13:30"
    )
    assert (
        format_title(RuleCode.TASK_PARTIAL_FLAGGED, task="Tax return", placed="60m", short="30m")
        == "Tax return: 60m placed, 30m short"
    )
    assert format_title(RuleCode.MEETING_FIXED) == ""


def test_rule_codes_serialise_as_their_names() -> None:
    """The engine log stores the code as text; a rename would break old rows."""
    assert RuleCode.TASK_NO_SLOT.value == "TASK_NO_SLOT"
    assert f"{RuleCode.PRAYER_QADA}" == "PRAYER_QADA"
