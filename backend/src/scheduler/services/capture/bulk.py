"""Capture and bulk import: drafts, review batches and a per-row commit (BE-22, CAP-1..8).

The parser (slice 1) decides what a line says; this module decides what happens to it. A
paste becomes an ``import_batch`` holding the draft rows, the owner edits rows in place, and
a commit turns each included row into a task through `services/tasks.create` — the same call
the UI makes, so a bulk row obeys every rule a single capture does (AGT-1 by construction).

A commit is per-row: one rejected row never rolls back the ones that were created, which is
the whole point of the review table (UX-10, AGT-5).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.models import OWNER_ID, AgentToken, ImportBatch
from scheduler.schemas.capture import DraftRow
from scheduler.schemas.capture_bulk import (
    BatchCommitOut,
    BatchStats,
    BulkCommitOut,
    CaptureParseOut,
    DraftPatch,
    ImportBatchOut,
    RowResult,
)
from scheduler.schemas.tasks import TaskIn
from scheduler.services import planning
from scheduler.services import tasks as tasks_service
from scheduler.services.actor import ActorContext
from scheduler.services.capture import llm_parse
from scheduler.services.capture.parser import (
    ParseContext,
    build_context,
    deadline_instant,
    parse_line,
    parse_rows,
)
from scheduler.services.settings import AppSettings, get_settings

logger = logging.getLogger(__name__)

#: Where a row's estimate came from, when it did not come from the text.
EST_LAST_SIMILAR = "last_similar"
EST_LLM = "llm"


class CaptureError(RuntimeError):
    """A capture request the owner must fix; carries the error envelope's code and status."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 422,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details = details or {}


def _today(session: Session) -> tuple[ParseContext, AppSettings]:
    from zoneinfo import ZoneInfo

    settings = get_settings(session)
    zone = ZoneInfo(settings.general.timezone)
    today = now().astimezone(zone).date()
    return build_context(session, today), settings


# ---------- single line ---------------------------------------------------------


def _enabled(settings: AppSettings, kind: str) -> set[str]:
    return {entry.key for entry in settings.vocabulary if entry.kind == kind and entry.enabled}


def _merge_llm(draft: DraftRow, rows: Sequence[dict[str, Any]], settings: AppSettings) -> DraftRow:
    """Fill only what the deterministic parser left empty; never overwrite, never guess."""
    if not rows:
        return draft
    candidate = rows[0]
    update: dict[str, Any] = {}
    if draft.est_min is None:
        raw = candidate.get("est_min")
        if isinstance(raw, int) and raw > 0:
            grid = settings.block_rules.slot_granularity_min
            update["est_min"] = max(grid, round(raw / grid) * grid)
            update["est_source"] = EST_LLM
    checks = (
        ("priority_key", "priority"),
        ("subject_key", "subject"),
        ("effort_key", "effort"),
        ("split_key", "split_mode"),
    )
    for field, kind in checks:
        if getattr(draft, field) is not None:
            continue
        raw = candidate.get(field)
        if isinstance(raw, str) and raw in _enabled(settings, kind):
            update[field] = raw
    if draft.deadline is None:
        raw = candidate.get("deadline")
        if isinstance(raw, str):
            try:
                from datetime import date

                update["deadline"] = date.fromisoformat(raw)
            except ValueError:
                pass
    # A subject the model supplied does not pull its calendar default in this slice: the
    # review table shows the row and the owner sets the calendar in one click (D-90).
    merged = draft.model_copy(update=update)
    if merged.est_min is not None and "missing_estimate" in merged.issues:
        merged = merged.model_copy(
            update={"issues": [issue for issue in merged.issues if issue != "missing_estimate"]}
        )
    return merged


def parse_draft(
    actor: ActorContext,
    session: Session,
    text: str,
    *,
    use_llm: bool = False,
) -> CaptureParseOut:
    """Read one line; optionally let the model fill what the parser left empty."""
    del actor
    context, settings = _today(session)
    draft = parse_line(text, context=context)
    if not use_llm or not settings.llm.enabled:
        return CaptureParseOut(draft=draft)
    result = llm_parse.parse_tasks(session, text=text, today=context.today)
    if not result.used:
        return CaptureParseOut(draft=draft, llm_used=False, llm_error=result.error)
    return CaptureParseOut(draft=_merge_llm(draft, result.rows, settings), llm_used=True)


# ---------- batches -------------------------------------------------------------


def _stats(rows: Sequence[DraftRow]) -> BatchStats:
    complete = [
        row
        for row in rows
        if row.include and row.est_min is not None and row.priority_key and row.calendar_id
    ]
    return BatchStats(
        parsed=len(rows),
        complete=len(complete),
        missing_est=sum(1 for row in rows if row.est_min is None),
        no_calendar=sum(1 for row in rows if row.calendar_id is None),
        will_schedule=len(complete),
        will_flag=sum(1 for row in rows if row not in complete),
        dependencies=sum(len(row.depends_on_rows) + len(row.depends_on_task_ids) for row in rows),
    )


def _batch_out(batch: ImportBatch) -> ImportBatchOut:
    rows = [DraftRow.model_validate(raw) for raw in batch.rows]
    return ImportBatchOut(
        id=batch.id,
        source=batch.source,
        status=batch.status,
        rows=rows,
        stats=_stats(rows),
    )


def _require_batch(session: Session, batch_id: UUID) -> ImportBatch:
    batch = session.get(ImportBatch, batch_id)
    if batch is None:
        raise CaptureError("BATCH_NOT_FOUND", "No such import batch.", 404)
    return batch


def start_batch(actor: ActorContext, session: Session, text: str, *, source: str) -> ImportBatchOut:
    """Parse a paste into a draft batch the review table can edit."""
    if source not in {"nl", "bulk"}:
        raise CaptureError("INVALID_SOURCE", f"'{source}' is not a capture source.", 422)
    context, _settings = _today(session)
    rows = parse_rows(text, context=context)
    if not rows:
        raise CaptureError("EMPTY_CAPTURE", "The paste had no lines to import.", 422)
    batch = ImportBatch(
        user_id=OWNER_ID,
        source=source,
        raw_text=text,
        rows=[row.model_dump(mode="json") for row in rows],
        created_by=actor.actor,
    )
    session.add(batch)
    session.flush()
    return _batch_out(batch)


def get_batch(session: Session, batch_id: UUID) -> ImportBatchOut:
    """Read a batch and its rows."""
    return _batch_out(_require_batch(session, batch_id))


def _check_edit(session: Session, draft: DraftRow) -> None:
    """The same vocabulary rules `TaskIn` enforces, against the settings."""
    settings = get_settings(session)
    for field, kind in (
        ("priority_key", "priority"),
        ("subject_key", "subject"),
        ("effort_key", "effort"),
        ("split_key", "split_mode"),
    ):
        value = getattr(draft, field)
        if value is not None and value not in _enabled(settings, kind):
            raise CaptureError(
                "UNKNOWN_VOCAB",
                f"{field} '{value}' is not an enabled {kind} option.",
                details={"field": field, "kind": kind, "key": value},
            )


def patch_row(
    actor: ActorContext, session: Session, batch_id: UUID, row_number: int, patch: DraftPatch
) -> ImportBatchOut:
    """Edit one draft row; only the fields sent change."""
    del actor
    batch = _require_batch(session, batch_id)
    if batch.status != "draft":
        raise CaptureError("BATCH_CLOSED", f"This batch is already {batch.status}.", 409)
    rows = [DraftRow.model_validate(raw) for raw in batch.rows]
    index = next((item.row for item in rows if item.row == row_number), None)
    if index is None:
        raise CaptureError("ROW_NOT_FOUND", f"Row {row_number} is not in this batch.", 404)
    current = rows[index - 1]
    changes = patch.model_dump(exclude_unset=True)
    updated = current.model_copy(update=changes)
    _check_edit(session, updated)
    if updated.est_min is None:
        issues = set(updated.issues)
        issues.add("missing_estimate")
        updated = updated.model_copy(update={"issues": sorted(issues)})
    else:
        updated = updated.model_copy(
            update={
                "issues": [i for i in updated.issues if i != "missing_estimate"],
                "est_source": updated.est_source or "edited",
            }
        )
    if updated.calendar_id is not None:
        updated = updated.model_copy(
            update={"issues": [i for i in updated.issues if i != "no_calendar"]}
        )
    rows[index - 1] = updated
    batch.rows = [item.model_dump(mode="json") for item in rows]
    session.flush()
    return _batch_out(batch)


def discard(actor: ActorContext, session: Session, batch_id: UUID) -> ImportBatchOut:
    """Throw a draft away without creating anything."""
    del actor
    batch = _require_batch(session, batch_id)
    if batch.status == "committed":
        raise CaptureError("BATCH_CLOSED", "This batch is already committed.", 409)
    batch.status = "discarded"
    session.flush()
    return _batch_out(batch)


def _task_in(session: Session, draft: DraftRow, linked: dict[int, UUID]) -> TaskIn:
    """The `TaskIn` a draft row means — the same shape a single capture would send."""
    _context, settings = _today(session)
    zone = _context.tz
    depends = [linked[number] for number in draft.depends_on_rows if number in linked]
    depends.extend(draft.depends_on_task_ids)
    return TaskIn(
        title=draft.title,
        notes=draft.notes,
        est_min=draft.est_min,
        priority_key=draft.priority_key,
        deadline=(deadline_instant(draft.deadline, settings, zone) if draft.deadline else None),
        effort_key=draft.effort_key,
        split_key=draft.split_key,
        subject_key=draft.subject_key,
        calendar_id=draft.calendar_id,
        depends_on=depends,
    )


def commit(
    actor: ActorContext,
    session: Session,
    batch_id: UUID,
    *,
    rows: Iterable[int] | None = None,
    then_plan: bool = False,
) -> BatchCommitOut:
    """Create one task per included row; a rejected row never undoes a created one."""
    batch = _require_batch(session, batch_id)
    if batch.status != "draft":
        raise CaptureError("BATCH_CLOSED", f"This batch is already {batch.status}.", 409)
    drafts = [DraftRow.model_validate(raw) for raw in batch.rows]
    wanted = set(rows) if rows is not None else {row.row for row in drafts if row.include}
    unknown = sorted(wanted - {row.row for row in drafts})
    if unknown:
        raise CaptureError(
            "ROW_NOT_FOUND", f"Rows {unknown} are not in this batch.", 404, {"rows": unknown}
        )

    results: list[RowResult] = []
    linked: dict[int, UUID] = {}
    for draft in drafts:
        if draft.row not in wanted:
            continue
        try:
            with session.begin_nested():
                created = tasks_service.create(actor, session, _task_in(session, draft, linked))
            linked[draft.row] = created.id
            results.append(RowResult(row=draft.row, status="created", task_id=created.id))
        except tasks_service.TaskValidationError as error:
            results.append(RowResult(row=draft.row, status="rejected", reason=error.code))
            logger.info("capture row rejected: row=%s code=%s", draft.row, error.code)

    created_any = any(item.status == "created" for item in results)
    if created_any:
        batch.status = "committed"
        batch.committed_at = now()
    session.flush()
    plan_run_id: UUID | None = None
    if then_plan and created_any:
        plan_run_id = planning.run(actor, session, "manual").id
    return BatchCommitOut(
        batch_id=batch.id,
        status=batch.status,
        results=results,
        plan_run_id=plan_run_id,
    )


def _batch_max(actor: ActorContext, session: Session) -> int:
    """The token's batch maximum, or the ``agent`` settings default for the owner."""
    if actor.token_id is not None:
        token = session.get(AgentToken, actor.token_id)
        if token is not None:
            return token.batch_max
    return get_settings(session).agent.default_batch_max


def _unique_rows(rows: Sequence[DraftRow]) -> list[DraftRow]:
    numbers = [row.row for row in rows]
    if len(set(numbers)) != len(numbers):
        raise CaptureError(
            "DUPLICATE_ROW",
            "Two rows share a row number.",
            422,
            {"rows": numbers},
        )
    return sorted(rows, key=lambda item: item.row)


def bulk_commit(actor: ActorContext, session: Session, rows: Sequence[DraftRow]) -> BulkCommitOut:
    """The agent's one-shot path: create the rows now, or store them for approval (AGT-11).

    A token whose ``tasks.create`` is auto-approved writes immediately (AGT-4's typical grant);
    one that is not gets a ``bulk_create`` proposal **and** an ``import_batch``, so the owner
    reviews the same table a paste would produce (CAP-4 parity).
    """
    from scheduler.models import AgentProposal  # noqa: PLC0415

    ordered = _unique_rows(rows)
    limit = _batch_max(actor, session)
    if len(ordered) > limit:
        raise CaptureError(
            "BATCH_TOO_LARGE",
            f"This caller may submit at most {limit} rows at once.",
            422,
            {"batch_max": limit, "rows": len(ordered)},
        )

    if actor.is_agent and actor.token_id is not None:
        token = session.get(AgentToken, actor.token_id)
        approved = token is not None and "tasks.create" in token.auto_approve
        if token is None or token.status != "active":
            raise CaptureError("AGENT_TOKEN_INVALID", "The agent token is revoked.", 401)
        if approved:
            # AGT-4/AGT-7: the AUTO marker is data on the record, not a note in the log.
            from dataclasses import replace  # noqa: PLC0415

            actor = replace(actor, auto_approved=True)
        else:
            batch = ImportBatch(
                user_id=OWNER_ID,
                source="agent",
                raw_text="",
                rows=[row.model_dump(mode="json") for row in ordered],
                created_by=actor.actor,
            )
            session.add(batch)
            session.flush()
            proposal = AgentProposal(
                user_id=OWNER_ID,
                token_id=token.id,
                scope="tasks.create",
                kind="bulk_create",
                payload={"batch_id": str(batch.id)},
                summary=f"Create {len(ordered)} tasks from an agent bulk import",
                status="pending",
            )
            session.add(proposal)
            session.flush()
            return BulkCommitOut(status="held", proposal_id=proposal.id, batch_id=batch.id)

    results: list[RowResult] = []
    linked: dict[int, UUID] = {}
    for draft in ordered:
        try:
            with session.begin_nested():
                created = tasks_service.create(actor, session, _task_in(session, draft, linked))
            linked[draft.row] = created.id
            results.append(RowResult(row=draft.row, status="created", task_id=created.id))
        except tasks_service.TaskValidationError as error:
            results.append(RowResult(row=draft.row, status="rejected", reason=error.code))
    session.flush()
    return BulkCommitOut(status="created", results=results)


def latest_draft(session: Session) -> ImportBatchOut | None:
    """The newest draft batch — what a reloaded review table should show."""
    batch = session.scalar(
        select(ImportBatch)
        .where(ImportBatch.user_id == OWNER_ID, ImportBatch.status == "draft")
        .order_by(ImportBatch.created_at.desc())
        .limit(1)
    )
    return _batch_out(batch) if batch is not None else None
