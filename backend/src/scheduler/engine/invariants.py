"""Post-run invariants (03-engine §7) — the stub EN-01 plants, EN-12 fills.

:func:`check` is called by the planner on every run, so it has to exist from the
first commit; today it returns ``None`` and EN-12 puts the real assertions in.
:class:`EngineInvariantError` is the only exception type the engine may raise for a
broken guarantee: the service turns it into a ``system``-category engine-log entry
and refuses to apply the plan.
"""

from __future__ import annotations

from scheduler.engine.types import PlanInput, PlanOutput


class EngineInvariantError(RuntimeError):
    """A guarantee of §7 was violated — the plan must not be applied."""

    code: str
    detail: str

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def check(out: PlanOutput, inp: PlanInput) -> None:
    """Assert §7's invariants over a finished run (filled in by EN-12)."""
    return None
