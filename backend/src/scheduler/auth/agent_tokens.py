"""Agent token format, hashing and lookup (AGT-9, BE-21 step 1).

A token is shown once, in the create response, and never stored: the table keeps
``sha256(token)`` and a short prefix so the owner can recognise a row in the list. A revoked
token keeps its row and its past attribution (AGT-9 is forward-only).
"""

from __future__ import annotations

import hashlib
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.constants import AGENT_TOKEN_BYTES
from scheduler.models import AgentToken

#: The prefix every agent token carries, so a leaked string is recognisable.
TOKEN_PREFIX = "sch_"
#: How much of the token the list shows; not enough to reconstruct it.
DISPLAY_CHARS = 8


def mint() -> str:
    """Return a new plaintext token; the only time it exists outside the caller."""
    return f"{TOKEN_PREFIX}{secrets.token_urlsafe(AGENT_TOKEN_BYTES)}"


def digest(token: str) -> bytes:
    """The stored form of a token."""
    return hashlib.sha256(token.encode()).digest()


def display(token: str) -> str:
    """The prefix shown in the token list."""
    return token[len(TOKEN_PREFIX) : len(TOKEN_PREFIX) + DISPLAY_CHARS]


def resolve(session: Session, token: str) -> AgentToken | None:
    """Return the active token row for ``token``, or ``None``."""
    if not token.startswith(TOKEN_PREFIX):
        return None
    return session.scalar(
        select(AgentToken).where(
            AgentToken.token_hash == digest(token), AgentToken.status == "active"
        )
    )
