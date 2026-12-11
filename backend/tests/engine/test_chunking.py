from __future__ import annotations

import pytest

from scheduler.engine.chunking import merge_units, next_chunk


@pytest.mark.parametrize(
    ("needed", "usable", "minimum", "maximum", "behaviour", "units", "expected"),
    [
        (120, 300, 30, 180, "auto", [], 120),
        (120, 100, 30, 180, "auto", [], 90),
        (45, 40, 30, 180, "auto", [], None),
        (120, 25, 30, 180, "auto", [], None),
        (20, 25, 30, 180, "auto", [], 20),
        (210, 60, 30, 180, "auto", [], 60),
        (105, 200, 30, 180, "atomic", [], 105),
        (105, 100, 30, 180, "atomic", [], None),
        (120, 75, 30, 180, "subtasks", [30, 30, 45, 15], 60),
        (120, 75, 30, 180, "subtasks", [], None),
        (200, 220, 30, 180, "subtasks", [200], 200),
        (200, 175, 30, 180, "subtasks", [200], None),
    ],
)
def test_next_chunk_table(
    needed: int,
    usable: int,
    minimum: int,
    maximum: int,
    behaviour: str,
    units: list[int],
    expected: int | None,
) -> None:
    granularity = 5
    result = next_chunk(
        needed,
        usable,
        minimum=minimum,
        maximum=maximum,
        granularity=granularity,
        behaviour=behaviour,
        units=units,
    )

    assert result == expected


@pytest.mark.parametrize(
    ("units", "minimum", "expected"),
    [
        ([15, 15, 15], 30, [45]),
        ([45], 30, [45]),
        ([10], 30, [10]),
        ([30, 30, 45, 15], 30, [30, 30, 60]),
        ([], 30, []),
    ],
)
def test_merge_units(units: list[int], minimum: int, expected: list[int]) -> None:
    original = list(units)

    assert merge_units(units, minimum) == expected
    assert units == original


def test_next_chunk_rejects_unknown_behaviour() -> None:
    with pytest.raises(ValueError, match="Unknown split behaviour"):
        next_chunk(
            60,
            60,
            minimum=30,
            maximum=120,
            granularity=5,
            behaviour="other",
            units=[],
        )
