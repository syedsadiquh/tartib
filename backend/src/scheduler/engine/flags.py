"""Deterministic flag collection for one engine run."""

from __future__ import annotations

from scheduler.engine.state import State
from scheduler.engine.types import Flag


def collect_flags(st: State) -> tuple[Flag, ...]:
    """Return one flag per rule and subject, ordered for stable output."""
    unique: dict[tuple[str, int], Flag] = {}
    for flag in st.flags:
        unique.setdefault((flag.code.value, flag.subject_id.int), flag)
    return tuple(unique[key] for key in sorted(unique))
