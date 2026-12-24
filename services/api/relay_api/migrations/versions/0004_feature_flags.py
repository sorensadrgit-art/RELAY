"""feature_flags.updated_by and the API role's right to write flags (M17 admin controls)

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE feature_flags ADD COLUMN updated_by uuid")
    op.execute("GRANT INSERT, UPDATE ON feature_flags TO relay_api")


def downgrade() -> None:
    op.execute("REVOKE INSERT, UPDATE ON feature_flags FROM relay_api")
    op.execute("ALTER TABLE feature_flags DROP COLUMN IF EXISTS updated_by")
