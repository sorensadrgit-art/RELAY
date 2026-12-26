"""Provider request counts, and the worker may remove old audit rows

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE provider_usage (provider text NOT NULL, period date NOT NULL, "
        "count integer NOT NULL, PRIMARY KEY (provider, period))"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON provider_usage TO relay_worker")
    op.execute("GRANT DELETE ON audit_events TO relay_worker")


def downgrade() -> None:
    op.execute("REVOKE DELETE ON audit_events FROM relay_worker")
    op.execute("DROP TABLE IF EXISTS provider_usage")
