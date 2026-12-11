"""Grid-aware task chunk sizes and ordered subtask unit merging."""

from __future__ import annotations


def merge_units(units: list[int], minimum: int) -> list[int]:
    """Merge adjacent small subtask weights so no remainder is stranded below minimum."""
    merged: list[int] = []
    pending = 0
    for unit in units:
        pending += unit
        if pending >= minimum:
            merged.append(pending)
            pending = 0
    if pending:
        if merged:
            merged[-1] += pending
        else:
            merged.append(pending)
    return merged


def next_chunk(
    needed: int,
    usable: int,
    *,
    minimum: int,
    maximum: int,
    granularity: int,
    behaviour: str,
    units: list[int],
) -> int | None:
    """Return the next whole, atomic, auto, or subtask chunk for one free slot."""
    length = (usable // granularity) * granularity
    if behaviour == "atomic":
        return needed if length >= needed else None
    if behaviour == "auto":
        if needed <= minimum:
            return needed if length >= needed else None
        cap = min(length, maximum, needed)
        if cap < minimum:
            return None
        if cap == needed:
            return needed
        remainder = needed - cap
        if remainder < minimum:
            alternative = needed - minimum
            return alternative if alternative >= minimum else None
        return cap
    if behaviour == "subtasks":
        merged = merge_units(units, minimum)
        if not merged:
            return None
        cap = min(length, maximum)
        if merged[0] > cap:
            return merged[0] if length >= merged[0] else None
        placed = 0
        for unit in merged:
            if placed + unit > cap:
                break
            placed += unit
        return placed or None
    raise ValueError(f"Unknown split behaviour: {behaviour}")
