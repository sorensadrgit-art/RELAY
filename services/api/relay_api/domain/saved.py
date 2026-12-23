"""Receipts as the owner reads them back, and the receipts they chose to keep."""

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from relay_api.domain.tasks import decode_cursor, encode_cursor
from relay_api.errors import ApiError
from relay_api.schemas import ReceiptRead, SavedList, SavedRead


async def read_receipt(conn: AsyncConnection, task_id: UUID) -> ReceiptRead:
    row = (
        await conn.execute(
            text(
                "SELECT t.id AS task_id, r.status, r.confirmed, r.uncertain, r.missing, "
                "r.next_action, r.created_at FROM tasks t "
                "LEFT JOIN receipts r ON r.task_id = t.id WHERE t.id = :t"
            ),
            {"t": task_id},
        )
    ).first()
    if row is None:
        raise ApiError(404, "NOT_FOUND", "Task not found")
    if row.status is None:
        raise ApiError(404, "RECEIPT_NOT_READY", "The task has no receipt yet")
    return ReceiptRead.model_validate(dict(row._mapping))


async def save(conn: AsyncConnection, owner_id: UUID, task_id: UUID) -> None:
    await read_receipt(conn, task_id)  # 404s before any write
    await conn.execute(
        text(
            "INSERT INTO saved_receipts (owner_id, task_id) VALUES (:o, :t) "
            "ON CONFLICT (owner_id, task_id) DO NOTHING"
        ),
        {"o": owner_id, "t": task_id},
    )


async def unsave(conn: AsyncConnection, task_id: UUID) -> None:
    result = await conn.execute(
        text("DELETE FROM saved_receipts WHERE task_id = :t"), {"t": task_id}
    )
    if result.rowcount == 0:
        raise ApiError(404, "NOT_FOUND", "Receipt is not saved")


async def list_saved(conn: AsyncConnection, cursor: str | None, limit: int) -> SavedList:
    """Keyset on (saved_at DESC, task_id DESC); the cursor format is shared with tasks."""
    params: dict[str, object] = {"n": limit + 1}
    where = ""
    if cursor is not None:
        params["c_at"], params["c_id"] = decode_cursor(cursor)
        where = "WHERE (s.saved_at, s.task_id) < (:c_at, :c_id) "
    rows = (
        await conn.execute(
            text(
                "SELECT s.task_id, t.objective, r.status, s.saved_at FROM saved_receipts s "  # noqa: S608
                "JOIN tasks t ON t.id = s.task_id JOIN receipts r ON r.task_id = s.task_id "
                f"{where}ORDER BY s.saved_at DESC, s.task_id DESC LIMIT :n"
            ),
            params,
        )
    ).all()
    items = [SavedRead.model_validate(dict(r._mapping)) for r in rows[:limit]]
    next_cursor = (
        encode_cursor(items[-1].saved_at, items[-1].task_id) if len(rows) > limit else None
    )
    return SavedList(items=items, next_cursor=next_cursor)
