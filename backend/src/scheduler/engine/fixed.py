"""Placement of fixed meetings, user-pinned blocks, and frozen history."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid5

from scheduler.engine.occupancy import Occupied
from scheduler.engine.rules import RuleCode, format_title
from scheduler.engine.state import State
from scheduler.engine.types import FixedBlock, Flag, Interval, LogEntry, Meeting

FixedInput = FixedBlock | Meeting


def meeting_ref_id(meeting_id: str) -> UUID:
    """Return a stable UUID for an external meeting ID used by UUID-only engine fields."""
    return uuid5(NAMESPACE_URL, f"tartib:meeting:{meeting_id}")


def _start(block: FixedInput) -> datetime:
    return block.start


def _sort_id(block: FixedInput) -> str:
    return block.id if isinstance(block, Meeting) else str(block.placement_id)


def _ordered(blocks: Iterable[FixedInput]) -> list[FixedInput]:
    return sorted(
        blocks,
        key=lambda block: (_start(block).astimezone(UTC), _sort_id(block)),
    )


def _interval(block: FixedInput) -> Interval:
    return Interval(block.start, block.end)


def _kind(block: FixedInput) -> str:
    return "meeting" if isinstance(block, Meeting) else block.kind


def _ref(block: FixedInput) -> tuple[str, UUID]:
    if isinstance(block, Meeting):
        return "meeting", meeting_ref_id(block.id)
    return block.ref_type, block.ref_id


def _placement_id(block: FixedInput) -> UUID:
    return meeting_ref_id(block.id) if isinstance(block, Meeting) else block.placement_id


def _title(block: FixedInput) -> str:
    return block.summary if isinstance(block, Meeting) else block.title


def _buffer_after(st: State, block: FixedInput) -> int:
    if isinstance(block, Meeting) or block.block_kind != "task_chunk" or block.effort_key is None:
        return 0
    return st.inp.settings.buffers_by_effort.get(block.effort_key, 0)


def _log_pinned(st: State, block: FixedBlock) -> None:
    if block.placement_id in st.logged_pinned_ids:
        return
    st.logged_pinned_ids.add(block.placement_id)
    st.log.append(
        LogEntry(
            rule=RuleCode.PINNED_LEFT_ALONE,
            subject_type="placement",
            subject_id=block.placement_id,
            title=format_title(RuleCode.PINNED_LEFT_ALONE),
            detail=block.title,
            effect={"placement_id": str(block.placement_id)},
        )
    )


def _add_occupancy(st: State, block: FixedInput, rank_key: str) -> None:
    st.occupancy.add(
        Occupied(
            interval=_interval(block),
            buffer_after_min=_buffer_after(st, block),
            kind=_kind(block),
            rank_key=rank_key,
            ref=_ref(block),
            title=_title(block),
            placement_id=block.placement_id if isinstance(block, FixedBlock) else None,
        )
    )


def place_fixed(
    st: State,
    blocks: Iterable[FixedInput],
    rank_key: str,
    conflict_code: RuleCode,
) -> None:
    """Keep fixed blocks, flag conflicts with higher ranks, then occupy their time."""
    for block in _ordered(blocks):
        clashes = st.occupancy.overlapping(_interval(block))
        if rank_key == "pinned":
            clashes = [item for item in clashes if item.kind != "meeting"]
        if clashes:
            conflict_ids = tuple(
                sorted({item.ref[1] for item in clashes}, key=lambda item: item.int)
            )
            other = ", ".join(item.title for item in clashes)
            if conflict_code == RuleCode.PINNED_CONFLICT:
                detail = format_title(conflict_code, title=_title(block), other=other)
            else:
                detail = format_title(conflict_code, other=other)
            st.flags.append(
                Flag(
                    code=conflict_code,
                    subject_type="placement",
                    subject_id=_placement_id(block),
                    title=_title(block),
                    detail=detail,
                    blocked_by=conflict_ids,
                )
            )

        _add_occupancy(st, block, rank_key)
        if rank_key == "pinned" and isinstance(block, FixedBlock):
            _log_pinned(st, block)


def place_meetings(st: State) -> None:
    """Register read-only meetings in deterministic order."""
    place_fixed(st, st.inp.meetings, "meetings", RuleCode.MEETING_CONFLICT)


def place_pinned(st: State) -> None:
    """Register user-owned pinned placements and log each one once per run."""
    pinned = (block for block in st.inp.fixed if block.kind == "pinned")
    place_fixed(st, pinned, "pinned", RuleCode.PINNED_CONFLICT)


def place_frozen(st: State) -> None:
    """Reserve started-before-now blocks before any other planning phase."""
    frozen = (block for block in st.inp.fixed if block.kind == "frozen")
    for block in _ordered(frozen):
        _add_occupancy(st, block, "frozen")
