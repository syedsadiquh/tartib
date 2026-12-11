"""Change-safety classification (03-engine §8.4, D-14)."""

from __future__ import annotations

from datetime import UTC, timedelta

from scheduler.engine.rules import RuleCode
from scheduler.engine.types import Change, PlanInput, PlanOutput


def classify(change: Change, inp: PlanInput, out: PlanOutput) -> str:
    """Return ``safe`` only when the accepted auto-apply rules allow it."""
    if change.kind == "create":
        target = change.to_interval
        if target is None or inp.settings.auto_apply_creates == "never":
            return "ask"
        released = any(interval.contains(target) for interval in inp.released)
        shrunk_for_task = change.ref_type == "task" and any(
            block.meta.get("shrunk_for_task_id") == str(change.ref_id) for block in out.blocks
        )
        if change.requires or shrunk_for_task:
            return "ask"
        if released:
            return "safe"
        flagged = any(
            flag.subject_type == "task" and flag.subject_id == change.ref_id for flag in out.flags
        )
        if flagged or change.meta.get("overflow"):
            return "ask"
        lead_edge = inp.now.astimezone(UTC) + timedelta(minutes=inp.settings.safe_create_lead_min)
        return "safe" if target.start.astimezone(UTC) >= lead_edge else "ask"

    if change.kind == "move":
        if change.meta.get("drift"):
            return "ask"
        return (
            "safe" if not change.cross_day or not inp.settings.ask_before_cross_day_moves else "ask"
        )

    if change.kind == "resize":
        if change.meta.get("drift"):
            return "ask"
        if change.ref_type == "habit":
            return "safe"
        if change.ref_type == "prayer":
            return "safe" if not change.cross_day else "ask"
        return "ask"

    if change.kind == "delete" and change.rule == RuleCode.PRECLEAN_SOURCE_CLOSED:
        return "safe"
    return "ask"
