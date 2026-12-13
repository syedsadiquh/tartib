"""Capture and bulk-import endpoints (BE-22): parse, review, commit (CAP-1..8, UX-10).

Reading a paste stores nothing until `mode=parse`; a commit creates one task per included row
through the same service the single-capture sheet uses, and reports each row's outcome.
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.responses import Response

from scheduler.api.deps import get_actor, get_session, require_scope
from scheduler.api.errors import DomainError, ErrorEnvelope
from scheduler.constants import API_PREFIX
from scheduler.schemas.capture_bulk import (
    BatchCommitIn,
    BatchCommitOut,
    BulkCommitIn,
    BulkCommitOut,
    BulkParseIn,
    CaptureParseIn,
    CaptureParseOut,
    DraftPatch,
    ImportBatchOut,
)
from scheduler.services.actor import ActorContext
from scheduler.services.capture import bulk as capture_bulk

router = APIRouter(prefix=API_PREFIX, tags=["capture"])

_UNAUTHORISED = {401: {"model": ErrorEnvelope, "description": "Authentication is required."}}
_SCOPE = {403: {"model": ErrorEnvelope, "description": "The token does not hold this scope."}}


def _error(exc: capture_bulk.CaptureError) -> DomainError:
    return DomainError(exc.code, exc.message, exc.status, exc.details)


@router.post(
    "/capture/parse",
    response_model=CaptureParseOut,
    summary="Parse one captured line",
    description=(
        "Reads a single line with the deterministic parser and returns the draft row it "
        "implies: duration, priority, deadline, subject and that subject's calendar and "
        "effort, with `issues` naming what it could not decide. Nothing is stored. With "
        "`use_llm` and `llm.enabled`, the model fills only the fields the parser left empty; "
        "a timeout falls back silently and reports `llm_used=false` with `llm_error`."
    ),
    responses={**_UNAUTHORISED, **_SCOPE, 500: {"model": ErrorEnvelope}},
    dependencies=[Depends(require_scope("tasks.create"))],
)
def parse_line(
    payload: CaptureParseIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> CaptureParseOut:
    """Return the draft row for one line; nothing is written."""
    return capture_bulk.parse_draft(actor, session, payload.text, use_llm=payload.use_llm)


@router.post(
    "/tasks/bulk",
    response_model=ImportBatchOut | BulkCommitOut,
    summary="Bulk-capture tasks: parse a paste, or commit rows in one call",
    description=(
        "**`mode=parse`** (201) splits a paste (lines, bullets, numbered lists, `|` columns), "
        "stores the rows as a draft `import_batch` and returns them with the header's stats; "
        "nothing is created until the batch is committed.\n\n"
        "**`mode=commit`** is the agent's one-shot path (CAP-4): rows go straight in, at most the "
        "caller's `batch_max` (422 `BATCH_TOO_LARGE`), one task per row through the same create "
        "service, with a per-row answer. A token whose `tasks.create` is **not** auto-approved "
        "gets **202** `{status: held, proposal_id, batch_id}` instead: the rows are stored as an "
        "`import_batch(source='agent')` so the owner reviews the same table a paste produces, and "
        "approving the proposal replays it."
    ),
    responses={
        201: {"model": ImportBatchOut, "description": "`mode=parse`: the draft batch."},
        200: {"model": BulkCommitOut, "description": "`mode=commit`: per-row outcomes."},
        202: {
            "model": BulkCommitOut,
            "description": "`mode=commit`: held for the owner's approval.",
        },
        **_UNAUTHORISED,
        **_SCOPE,
        422: {"model": ErrorEnvelope},
    },
    dependencies=[Depends(require_scope("tasks.create"))],
)
def bulk_tasks(
    payload: BulkParseIn | BulkCommitIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """Parse a paste into a review batch, or commit rows directly."""
    if isinstance(payload, BulkCommitIn):
        try:
            outcome = capture_bulk.bulk_commit(actor, session, payload.rows)
        except capture_bulk.CaptureError as exc:
            raise _error(exc) from exc
        status = 202 if outcome.status == "held" else 200
        return JSONResponse(status_code=status, content=outcome.model_dump(mode="json"))
    try:
        batch = capture_bulk.start_batch(actor, session, payload.text, source=payload.source)
    except capture_bulk.CaptureError as exc:
        raise _error(exc) from exc
    return JSONResponse(status_code=201, content=batch.model_dump(mode="json"))


@router.get(
    "/import-batches/{batch_id}",
    response_model=ImportBatchOut,
    summary="Read a review batch",
    description="The stored rows plus the stats, so a reload shows the same table.",
    responses={**_UNAUTHORISED, 404: {"model": ErrorEnvelope}},
)
def read_batch(
    batch_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> ImportBatchOut:
    """Return one batch."""
    del actor
    try:
        return capture_bulk.get_batch(session, batch_id)
    except capture_bulk.CaptureError as exc:
        raise _error(exc) from exc


@router.patch(
    "/import-batches/{batch_id}/rows/{row}",
    response_model=ImportBatchOut,
    summary="Edit one review row",
    description=(
        "Only the fields sent change. Vocabulary keys are validated against the settings, and "
        "`issues` is recomputed: filling the estimate clears `missing_estimate`, setting a "
        "calendar clears `no_calendar`. `include` untick a row without deleting it."
    ),
    responses={
        **_UNAUTHORISED,
        **_SCOPE,
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
        422: {"model": ErrorEnvelope},
    },
    dependencies=[Depends(require_scope("tasks.create"))],
)
def edit_row(
    batch_id: UUID,
    row: int,
    payload: DraftPatch,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> ImportBatchOut:
    """Apply a partial edit to one draft row."""
    try:
        return capture_bulk.patch_row(actor, session, batch_id, row, payload)
    except capture_bulk.CaptureError as exc:
        raise _error(exc) from exc


@router.post(
    "/import-batches/{batch_id}/commit",
    response_model=BatchCommitOut,
    summary="Commit a review batch",
    description=(
        "Creates one task per included row (or exactly `rows`) through the ordinary create "
        "service, so a bulk row obeys every rule a single capture does. The answer is per row "
        "(`created` with its task id, or `rejected` with the error code) and a partial failure "
        "never rolls back the rows that succeeded (AGT-5). With `then_plan`, the planner runs "
        "afterwards and its run id comes back — the 'Commit & preview plan' button."
    ),
    responses={
        **_UNAUTHORISED,
        **_SCOPE,
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
    },
    dependencies=[Depends(require_scope("tasks.create"))],
)
def commit_batch(
    batch_id: UUID,
    payload: BatchCommitIn,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> BatchCommitOut:
    """Create tasks for the selected rows, reporting each outcome."""
    try:
        return capture_bulk.commit(
            actor,
            session,
            batch_id,
            rows=payload.rows,
            then_plan=payload.then_plan,
        )
    except capture_bulk.CaptureError as exc:
        raise _error(exc) from exc


@router.post(
    "/import-batches/{batch_id}/discard",
    response_model=ImportBatchOut,
    summary="Discard a review batch",
    description="Throws the draft away; nothing was created, so nothing is undone.",
    responses={
        **_UNAUTHORISED,
        **_SCOPE,
        404: {"model": ErrorEnvelope},
        409: {"model": ErrorEnvelope},
    },
    dependencies=[Depends(require_scope("tasks.create"))],
)
def discard_batch(
    batch_id: UUID,
    actor: Annotated[ActorContext, Depends(get_actor)],
    session: Annotated[Session, Depends(get_session)],
) -> ImportBatchOut:
    """Mark a draft batch discarded."""
    try:
        return capture_bulk.discard(actor, session, batch_id)
    except capture_bulk.CaptureError as exc:
        raise _error(exc) from exc
