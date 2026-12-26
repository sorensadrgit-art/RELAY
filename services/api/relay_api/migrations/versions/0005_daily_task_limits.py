"""Counts for the daily task limits: per person and for everyone together

Revision ID: 0005
Revises: 0004
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # No reference to profiles: deleting an account must not reset the day's count.
    op.execute(
        "CREATE TABLE daily_task_counts (day date NOT NULL, owner_id uuid NOT NULL, "
        "count integer NOT NULL, PRIMARY KEY (day, owner_id))"
    )
    op.execute("CREATE TABLE daily_task_totals (day date PRIMARY KEY, count integer NOT NULL)")
    op.execute("ALTER TABLE daily_task_counts ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY daily_task_counts_api_owner ON daily_task_counts TO relay_api "
        "USING (owner_id = relay_owner_id()) WITH CHECK (owner_id = relay_owner_id())"
    )
    op.execute(
        "CREATE POLICY daily_task_counts_worker_all ON daily_task_counts TO relay_worker "
        "USING (true) WITH CHECK (true)"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON daily_task_counts, daily_task_totals TO relay_api")
    op.execute("GRANT SELECT, DELETE ON daily_task_counts, daily_task_totals TO relay_worker")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS daily_task_totals")
    op.execute("DROP TABLE IF EXISTS daily_task_counts")
