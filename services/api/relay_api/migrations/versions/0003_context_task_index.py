"""index context_artifacts(task_id): task deletion and attach look rows up by task

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE INDEX context_artifacts_task_id_idx ON context_artifacts (task_id)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS context_artifacts_task_id_idx")
