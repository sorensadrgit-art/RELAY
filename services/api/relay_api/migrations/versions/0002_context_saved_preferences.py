"""context artifacts, saved receipts, preferences

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

MAX_BYTES = 10_485_760  # 10 MiB (audit G-6)
MAX_SIDE = 4096

SCHEMA: tuple[str, ...] = (
    f"""
    CREATE TABLE context_artifacts (
      id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      owner_id   uuid NOT NULL REFERENCES profiles(owner_id),
      task_id    uuid REFERENCES tasks(id) ON DELETE CASCADE,
      media_type text NOT NULL CHECK (media_type IN ('image/png','image/jpeg','image/webp')),
      byte_size  integer NOT NULL CHECK (byte_size BETWEEN 1 AND {MAX_BYTES}),
      width      integer NOT NULL CHECK (width BETWEEN 1 AND {MAX_SIDE}),
      height     integer NOT NULL CHECK (height BETWEEN 1 AND {MAX_SIDE}),
      bytes      bytea NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours'
    )
    """,
    "CREATE INDEX context_artifacts_owner_idx ON context_artifacts (owner_id, task_id)",
    "CREATE INDEX context_artifacts_expiry_idx ON context_artifacts (expires_at)",
    """
    CREATE TABLE saved_receipts (
      owner_id uuid NOT NULL REFERENCES profiles(owner_id),
      task_id  uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      saved_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (owner_id, task_id)
    )
    """,
    "CREATE INDEX saved_receipts_owner_saved_idx ON saved_receipts "
    "(owner_id, saved_at DESC, task_id DESC)",
    "ALTER TABLE profiles ADD COLUMN preferences jsonb NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE context_artifacts ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE saved_receipts ENABLE ROW LEVEL SECURITY",
    "CREATE POLICY context_artifacts_api_owner ON context_artifacts TO relay_api "
    "USING (owner_id = relay_owner_id()) WITH CHECK (owner_id = relay_owner_id())",
    "CREATE POLICY saved_receipts_api_owner ON saved_receipts TO relay_api "
    "USING (owner_id = relay_owner_id()) WITH CHECK (owner_id = relay_owner_id())",
    # The worker purges artifacts when a task ends; it never reads saved receipts.
    "CREATE POLICY context_artifacts_worker_all ON context_artifacts TO relay_worker "
    "USING (true) WITH CHECK (true)",
    "GRANT SELECT, INSERT, UPDATE, DELETE ON context_artifacts, saved_receipts TO relay_api",
    # Task deletion and privacy deletion requests (RLS still scopes every row to the owner).
    "GRANT DELETE ON tasks, profiles, idempotency_records TO relay_api",
    "GRANT SELECT, DELETE ON context_artifacts TO relay_worker",
)


def upgrade() -> None:
    for stmt in SCHEMA:
        op.execute(stmt)


def downgrade() -> None:
    op.execute("REVOKE DELETE ON tasks, profiles, idempotency_records FROM relay_api")
    op.execute("DROP TABLE IF EXISTS saved_receipts CASCADE")
    op.execute("DROP TABLE IF EXISTS context_artifacts CASCADE")
    op.execute("ALTER TABLE profiles DROP COLUMN IF EXISTS preferences")
