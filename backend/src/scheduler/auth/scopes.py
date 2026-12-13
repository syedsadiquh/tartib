"""Agent scopes: the five that may be granted, and the three that never can (AGT-2, AGT-3).

`read` covers every read endpoint; the four write scopes are independent, because a token
that may create tasks need not be allowed to move blocks or push a plan to Google. Deleting
tasks, editing habits and changing settings have no scope at all, so they cannot even be
named — only a 403 from the dependency, never a token that quietly holds them.
"""

from __future__ import annotations

from collections.abc import Iterable

#: AGT-2: independently grantable permissions, in the order the UI shows them.
SCOPES: tuple[str, ...] = ("read", "tasks.create", "tasks.edit", "blocks.move", "plan.apply")

#: AGT-3: no token can hold these, and the error says so by name.
NEVER_GRANTABLE: tuple[str, ...] = (
    "tasks.delete",
    "habits",
    "habits.edit",
    "settings",
    "settings.write",
)


class ScopeError(ValueError):
    """A scope string outside :data:`SCOPES` (including a never-grantable one)."""


def validate(values: Iterable[str]) -> list[str]:
    """Return the scopes as a de-duplicated list, or raise naming the first bad value."""
    accepted: list[str] = []
    for value in values:
        if value in NEVER_GRANTABLE:
            raise ScopeError(f"'{value}' can never be granted to an agent (AGT-3).")
        if value not in SCOPES:
            raise ScopeError(f"'{value}' is not an agent scope; allowed: {', '.join(SCOPES)}.")
        if value not in accepted:
            accepted.append(value)
    if not accepted:
        raise ScopeError("A token needs at least one scope.")
    return accepted


def subset(values: Iterable[str], of: Iterable[str]) -> list[str]:
    """Return ``values`` when every one is also held in ``of``; auto-approve ⊆ scopes."""
    granted = set(of)
    checked = validate(values)
    missing = [value for value in checked if value not in granted]
    if missing:
        raise ScopeError(
            f"auto_approve may not exceed the token's scopes: {', '.join(missing)} are not granted."
        )
    return checked
