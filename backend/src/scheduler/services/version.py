"""BE-27 live version read: one cheap statement for the app's self-refresh loop (D-29)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from scheduler.clock import now
from scheduler.schemas.version import VersionOut
from scheduler.seed.defaults import SAFE_APPLIED_WINDOW_SEC, WORKER_HEARTBEAT_STALE_SEC

_VERSION_SQL = text(
    """
    SELECT
        COALESCE((SELECT version FROM data_version WHERE id = 1), 0) AS data_version,
        (SELECT id FROM plan_run ORDER BY started_at DESC, id DESC LIMIT 1) AS plan_run_id,
        (SELECT finished_at FROM plan_run ORDER BY started_at DESC, id DESC LIMIT 1)
            AS last_plan_at,
        COALESCE(
            (
                SELECT count(*)
                FROM plan_run p, jsonb_array_elements(p.changes) AS change
                WHERE p.status = 'proposed'
                  AND change->>'classification' = 'ask'
            ),
            0
        ) AS ask_count,
        COALESCE(
            (
                SELECT count(*)
                FROM plan_run p, jsonb_array_elements(p.changes) AS change
                WHERE p.status = 'applied'
                  AND p.applied_at IS NOT NULL
                  AND p.applied_at >= :cutoff
                  AND change->>'classification' = 'safe'
                  AND (change->>'id') = ANY (p.accepted_change_ids)
            ),
            0
        ) AS safe_applied_last_min,
        (SELECT beat_at FROM heartbeat WHERE name = 'worker') AS worker_beat_at
    """
)


def read(session: Session) -> VersionOut:
    """Return the current data version plus the plan/worker facts the UI shows."""
    instant = now()
    row = (
        session.execute(
            _VERSION_SQL,
            {"cutoff": instant - timedelta(seconds=SAFE_APPLIED_WINDOW_SEC)},
        )
        .mappings()
        .one()
    )
    beat_at = row["worker_beat_at"]
    worker_ok = beat_at is not None and beat_at >= instant - timedelta(
        seconds=WORKER_HEARTBEAT_STALE_SEC
    )
    return VersionOut(
        data_version=row["data_version"],
        plan_run_id=row["plan_run_id"],
        ask_count=row["ask_count"],
        safe_applied_last_min=row["safe_applied_last_min"],
        last_plan_at=row["last_plan_at"],
        worker_ok=worker_ok,
    )
