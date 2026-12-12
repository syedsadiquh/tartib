"""data version triggers

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-13 09:15:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: 02-data-model §2.9: every schedule-relevant write bumps the single-row counter.
BUMPED_TABLES: tuple[str, ...] = (
    "task",
    "subtask",
    "task_dependency",
    "habit",
    "habit_occurrence",
    "prayer_instance",
    "placement",
    "plan_run",
    "external_event",
    "app_setting",
    "vocab_item",
    "day_override",
)

# The upsert keeps the counter working after a test truncate wipes the single
# row: the first bump recreates it at 1 instead of silently updating nothing.
BUMP_FUNCTION = """
CREATE OR REPLACE FUNCTION bump_data_version() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO data_version (id, version, bumped_at) VALUES (1, 1, now())
    ON CONFLICT (id) DO UPDATE
        SET version = data_version.version + 1, bumped_at = now();
    RETURN NULL;
END $$;
"""


def upgrade() -> None:
    op.execute(BUMP_FUNCTION)
    # Hand-added: autogenerate cannot render triggers (§2.9 statement-level bump).
    for table in BUMPED_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_bump AFTER INSERT OR UPDATE OR DELETE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION bump_data_version()"
        )
    op.execute("INSERT INTO data_version (id) VALUES (1) ON CONFLICT (id) DO NOTHING")


def downgrade() -> None:
    for table in BUMPED_TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_bump ON {table}")
    op.execute("DROP FUNCTION IF EXISTS bump_data_version()")
