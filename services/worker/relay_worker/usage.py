"""Per-task usage ledger: counts and cents only, never content. The policy
controller reads it before every action; the orchestrator writes it when an
action is dispatched and when the model is charged."""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class UsageTotals:
    tool_actions: int
    est_cost_cents: int


class UsageLedger:
    async def record(
        self,
        conn: AsyncConnection,
        task_id: UUID,
        *,
        tool_actions: int = 0,
        model_in: int = 0,
        model_out: int = 0,
        est_cost_cents: int = 0,
    ) -> None:
        await conn.execute(
            text(
                "INSERT INTO usage_ledger (task_id, tool_actions, model_input_tokens, "
                "model_output_tokens, est_cost_cents) VALUES (:t, :a, :i, :o, :c) "
                "ON CONFLICT (task_id) DO UPDATE SET "
                "tool_actions = usage_ledger.tool_actions + EXCLUDED.tool_actions, "
                "model_input_tokens = usage_ledger.model_input_tokens "
                "+ EXCLUDED.model_input_tokens, "
                "model_output_tokens = usage_ledger.model_output_tokens "
                "+ EXCLUDED.model_output_tokens, "
                "est_cost_cents = usage_ledger.est_cost_cents + EXCLUDED.est_cost_cents, "
                "updated_at = now()"
            ),
            {"t": task_id, "a": tool_actions, "i": model_in, "o": model_out, "c": est_cost_cents},
        )

    async def read(self, conn: AsyncConnection, task_id: UUID) -> UsageTotals:
        row = (
            await conn.execute(
                text("SELECT tool_actions, est_cost_cents FROM usage_ledger WHERE task_id = :t"),
                {"t": task_id},
            )
        ).first()
        if row is None:
            return UsageTotals(0, 0)
        return UsageTotals(int(row.tool_actions), int(row.est_cost_cents))
