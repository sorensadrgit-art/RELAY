"""Interpret a RUNNING task's objective into a typed Intent and apply the outcome:
store it, pause for clarification (NEEDS_INPUT), or block on malformed model output."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.domain.events import append_event
from relay_api.domain.states import TaskState
from relay_api.domain.tasks import set_state
from relay_worker.providers.model import Intent, MalformedOutput, ModelProvider


async def interpret(conn: AsyncConnection, task_id: UUID, model: ModelProvider) -> Intent | None:
    """Returns the Intent to act on, or None when the task left RUNNING
    (NEEDS_INPUT or BLOCKED) and the job must be completed without dispatch."""
    task = (
        await conn.execute(
            text("SELECT state, revision, objective FROM tasks WHERE id = :t FOR UPDATE"),
            {"t": task_id},
        )
    ).one()
    context, answers = await _context_and_answers(conn, task_id)
    proposed = await model.propose_intent(task.objective, context, answers)
    current, revision = TaskState(task.state), int(task.revision)

    if isinstance(proposed, MalformedOutput):
        await set_state(conn, task_id, current, revision, TaskState.BLOCKED)
        await append_event(
            conn,
            task_id,
            "task.blocked",
            {"code": "MODEL_OUTPUT_INVALID", "message": "The model returned an unusable plan"},
        )
        return None
    if proposed.clarification is not None:
        await set_state(conn, task_id, current, revision, TaskState.NEEDS_INPUT)
        await append_event(conn, task_id, "task.needs_input", {"question": proposed.clarification})
        return None
    await conn.execute(
        text(
            "UPDATE tasks SET intent = CAST(:intent AS jsonb), "
            "success_predicate = CAST(:predicate AS jsonb), updated_at = now() WHERE id = :t"
        ),
        {
            "intent": proposed.model_dump_json(),
            "predicate": json.dumps(proposed.success_predicate),
            "t": task_id,
        },
    )
    return proposed


async def _context_and_answers(
    conn: AsyncConnection, task_id: UUID
) -> tuple[dict[str, Any], dict[str, str]]:
    rows = (
        await conn.execute(
            text(
                "SELECT type, payload FROM task_events WHERE task_id = :t "
                "AND type IN ('task.received', 'task.input_received') ORDER BY seq"
            ),
            {"t": task_id},
        )
    ).all()
    context: dict[str, Any] = {}
    answers: dict[str, str] = {}
    for row in rows:
        if row.type == "task.received":
            context = {k: v for k, v in row.payload.items() if k != "objective"}
        else:
            answers[str(len(answers) + 1)] = str(row.payload.get("answer", ""))
    return context, answers
