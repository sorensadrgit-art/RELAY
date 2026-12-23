"""core schema, app roles, row-level security

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TASK_STATES = (
    "RECEIVED",
    "NEEDS_INPUT",
    "QUEUED",
    "RUNNING",
    "VERIFYING",
    "VERIFIED",
    "PARTIAL",
    "BLOCKED",
    "FAILED",
    "CANCEL_REQUESTED",
    "CANCELLED",
    "OUTCOME_UNKNOWN",
)
_STATES_SQL = ", ".join(f"'{s}'" for s in TASK_STATES)

# Tables whose rows belong to a task; owner isolation goes through tasks.owner_id.
TASK_CHILD_TABLES = ("task_events", "jobs", "tool_actions", "evidence", "receipts", "usage_ledger")
OWNER_TABLES = ("profiles", "tasks", "idempotency_records")
# The worker never touches idempotency_records or profiles.
WORKER_TABLES = ("tasks", *TASK_CHILD_TABLES)
ALL_TABLES = (
    "usage_ledger",
    "receipts",
    "evidence",
    "tool_actions",
    "jobs",
    "idempotency_records",
    "task_events",
    "tasks",
    "profiles",
    "audit_events",
    "feature_flags",
)

SCHEMA: tuple[str, ...] = (
    """
    DO $$ BEGIN
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'relay_api') THEN
        CREATE ROLE relay_api NOLOGIN NOINHERIT;
      END IF;
      IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'relay_worker') THEN
        CREATE ROLE relay_worker NOLOGIN NOINHERIT;
      END IF;
    END $$;
    """,
    """
    CREATE FUNCTION relay_owner_id() RETURNS uuid LANGUAGE sql STABLE AS $$
      SELECT NULLIF(current_setting('app.owner_id', true), '')::uuid
    $$;
    """,
    """
    CREATE TABLE profiles (
      owner_id   uuid PRIMARY KEY,
      created_at timestamptz NOT NULL DEFAULT now()
    )
    """,
    f"""
    CREATE TABLE tasks (
      id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      owner_id          uuid NOT NULL REFERENCES profiles(owner_id),
      state             text NOT NULL CHECK (state IN ({_STATES_SQL})),
      objective         text NOT NULL CHECK (char_length(objective) BETWEEN 1 AND 2000),
      intent            jsonb,
      success_predicate jsonb,
      budget            jsonb NOT NULL DEFAULT '{{}}'::jsonb,
      revision          integer NOT NULL DEFAULT 0,
      created_at        timestamptz NOT NULL DEFAULT now(),
      updated_at        timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX tasks_owner_created_idx ON tasks (owner_id, created_at DESC, id DESC)
    """,
    """
    CREATE INDEX tasks_owner_live_idx ON tasks (owner_id)
      WHERE state IN ('RECEIVED','NEEDS_INPUT','QUEUED','RUNNING','VERIFYING','CANCEL_REQUESTED')
    """,
    """
    CREATE TABLE task_events (
      task_id uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      seq     integer NOT NULL CHECK (seq >= 1),
      type    text NOT NULL,
      payload jsonb NOT NULL DEFAULT '{}'::jsonb,
      at      timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (task_id, seq)
    )
    """,
    """
    CREATE TABLE idempotency_records (
      owner_id       uuid NOT NULL REFERENCES profiles(owner_id),
      key            text NOT NULL CHECK (char_length(key) BETWEEN 8 AND 128),
      payload_sha256 text NOT NULL CHECK (char_length(payload_sha256) = 64),
      task_id        uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      created_at     timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (owner_id, key)
    )
    """,
    """
    CREATE TABLE jobs (
      id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      task_id     uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      state       text NOT NULL CHECK (state IN ('queued','leased','done','dead')),
      attempt     integer NOT NULL DEFAULT 0,
      lease_until timestamptz,
      leased_by   text,
      run_after   timestamptz NOT NULL DEFAULT now(),
      last_error  text,
      created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE INDEX jobs_claim_idx ON jobs (run_after, created_at) WHERE state IN ('queued','leased')
    """,
    """
    CREATE TABLE tool_actions (
      id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      task_id     uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      seq         integer NOT NULL CHECK (seq >= 1),
      tool        text NOT NULL,
      request     jsonb NOT NULL,
      state       text NOT NULL CHECK (state IN
                  ('PROPOSED','DENIED','IN_FLIGHT','COMPLETED','FAILED','CANCELLED')),
      result      jsonb,
      started_at  timestamptz,
      finished_at timestamptz,
      created_at  timestamptz NOT NULL DEFAULT now(),
      UNIQUE (task_id, seq)
    )
    """,
    """
    CREATE TABLE evidence (
      id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      task_id        uuid NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
      tool_action_id uuid REFERENCES tool_actions(id) ON DELETE SET NULL,
      url            text NOT NULL,
      retrieved_at   timestamptz NOT NULL,
      excerpt        text NOT NULL CHECK (char_length(excerpt) <= 500),
      doc_sha256     text NOT NULL CHECK (char_length(doc_sha256) = 64),
      source_quality text NOT NULL
                     CHECK (source_quality IN ('OFFICIAL','ORGANIZATION','THIRD_PARTY')),
      created_at     timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE receipts (
      task_id     uuid PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
      status      text NOT NULL CHECK (status IN ('VERIFIED','PARTIAL','BLOCKED')),
      confirmed   jsonb NOT NULL DEFAULT '[]'::jsonb,
      uncertain   jsonb NOT NULL DEFAULT '[]'::jsonb,
      missing     jsonb NOT NULL DEFAULT '[]'::jsonb,
      next_action jsonb,
      created_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE usage_ledger (
      task_id             uuid PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
      tool_actions        integer NOT NULL DEFAULT 0,
      model_input_tokens  integer NOT NULL DEFAULT 0,
      model_output_tokens integer NOT NULL DEFAULT 0,
      est_cost_cents      integer NOT NULL DEFAULT 0,
      updated_at          timestamptz NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE audit_events (
      id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      at     timestamptz NOT NULL DEFAULT now(),
      actor  text NOT NULL,
      action text NOT NULL,
      target text,
      meta   jsonb NOT NULL DEFAULT '{}'::jsonb
    )
    """,
    """
    CREATE TABLE feature_flags (
      key        text PRIMARY KEY,
      enabled    boolean NOT NULL DEFAULT false,
      updated_at timestamptz NOT NULL DEFAULT now()
    )
    """,
)


def _policies() -> list[str]:
    stmts: list[str] = []
    for t in (*OWNER_TABLES, *TASK_CHILD_TABLES):
        stmts.append(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
    for t in OWNER_TABLES:
        stmts.append(
            f"CREATE POLICY {t}_api_owner ON {t} TO relay_api "
            f"USING (owner_id = relay_owner_id()) WITH CHECK (owner_id = relay_owner_id())"
        )
    for t in TASK_CHILD_TABLES:
        owns = (
            f"EXISTS (SELECT 1 FROM tasks t WHERE t.id = {t}.task_id "
            "AND t.owner_id = relay_owner_id())"
        )
        stmts.append(
            f"CREATE POLICY {t}_api_owner ON {t} TO relay_api USING ({owns}) WITH CHECK ({owns})"
        )
    for t in WORKER_TABLES:
        stmts.append(
            f"CREATE POLICY {t}_worker_all ON {t} TO relay_worker USING (true) WITH CHECK (true)"
        )
    return stmts


GRANTS = [
    "GRANT USAGE ON SCHEMA public TO relay_api, relay_worker",
    # API: owns task creation, idempotency, cancellation and input; reads everything of its owner.
    "GRANT SELECT, INSERT, UPDATE ON profiles, tasks, idempotency_records, jobs TO relay_api",
    "GRANT SELECT, INSERT ON task_events, audit_events TO relay_api",
    "GRANT SELECT ON tool_actions, evidence, receipts, usage_ledger, feature_flags TO relay_api",
    # Worker: leases jobs, drives task state, writes actions, evidence, receipts and usage.
    "GRANT SELECT, UPDATE ON tasks, jobs TO relay_worker",
    "GRANT SELECT, INSERT ON task_events, evidence, receipts, audit_events TO relay_worker",
    "GRANT SELECT, INSERT, UPDATE ON tool_actions, usage_ledger TO relay_worker",
    "GRANT SELECT ON feature_flags TO relay_worker",
]


def upgrade() -> None:
    # asyncpg runs one statement per prepared statement; never batch DDL in one string.
    for stmt in (*SCHEMA, *_policies(), *GRANTS):
        op.execute(stmt)


def downgrade() -> None:
    # Roles are cluster-level and shared with other databases; they are kept.
    for t in ALL_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS relay_owner_id()")
