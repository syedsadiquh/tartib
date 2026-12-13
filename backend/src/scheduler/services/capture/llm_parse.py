"""Ask the LLM to read one paste of tasks (IN-12, CAP-7, D-19).

The deterministic parser in BE-22 runs first and always wins; this module is the optional
second opinion for the fields it left empty. It never guesses: the prompt pins today's date,
the timezone and the exact allowed keys, asks for ``null`` when the text does not say, and
anything the model returns that is not a row object is dropped before BE-22 sees it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from string import Template

from sqlalchemy.orm import Session

from scheduler.integrations.llm import LlmClient, LlmUnavailable
from scheduler.services import secrets
from scheduler.services.settings import get_settings

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompt.txt"
#: The secret the owner stores in Settings → Secrets (IN-01, D-18).
API_KEY_SECRET = "llm_api_key"
#: The vocabulary kinds a parsed row may reference.
KEY_KINDS = ("subject", "priority", "effort", "split")


@dataclass(frozen=True, slots=True)
class LlmParseResult:
    """Rows the model returned, whether it ran, and why not when it did not."""

    rows: list[dict]
    used: bool
    error: str | None = None


def _prompt(*, today: date, timezone: str, vocabulary: dict[str, list[str]]) -> str:
    template = Template(PROMPT_PATH.read_text(encoding="utf-8"))
    return template.substitute(
        today=today.isoformat(),
        timezone=timezone,
        subjects=", ".join(vocabulary.get("subject", [])) or "(none)",
        priorities=", ".join(vocabulary.get("priority", [])) or "(none)",
        efforts=", ".join(vocabulary.get("effort", [])) or "(none)",
        splits=", ".join(vocabulary.get("split", [])) or "(none)",
    )


def _vocabulary(session: Session) -> dict[str, list[str]]:
    """Enabled keys per kind, in display order; the prompt may not name anything else."""
    settings = get_settings(session)
    grouped: dict[str, list[str]] = {kind: [] for kind in KEY_KINDS}
    for entry in sorted(settings.vocabulary, key=lambda item: (item.kind, item.sort, item.key)):
        if entry.enabled and entry.kind in grouped:
            grouped[entry.kind].append(entry.key)
    return grouped


def parse_tasks(
    session: Session,
    *,
    text: str,
    today: date,
    client: LlmClient | None = None,
) -> LlmParseResult:
    """Return the model's rows for ``text``; a failure is reported, never raised."""
    settings = get_settings(session)
    if not settings.llm.enabled:
        return LlmParseResult(rows=[], used=False, error="llm is disabled")
    api_key = secrets.get(session, API_KEY_SECRET)
    if not api_key:
        return LlmParseResult(rows=[], used=False, error="no LLM API key is stored")
    asker = client or LlmClient(
        api_key=api_key,
        base_url=settings.llm.base_url,
        model=settings.llm.model,
        timeout_sec=settings.llm.timeout_sec,
    )
    system = _prompt(
        today=today, timezone=settings.general.timezone, vocabulary=_vocabulary(session)
    )
    try:
        reply = asker.chat_json(system=system, user=text)
    except LlmUnavailable as error:
        logger.warning("llm capture fell back to the deterministic parser: %s", error)
        return LlmParseResult(rows=[], used=False, error=str(error))
    rows = reply.payload.get("rows")
    if not isinstance(rows, list):
        return LlmParseResult(rows=[], used=False, error="llm returned no rows")
    usable = [row for row in rows if isinstance(row, dict)]
    return LlmParseResult(rows=usable, used=True)
